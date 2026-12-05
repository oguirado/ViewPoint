# A2 · AB_GPU

**Status `PASS_AB_GPU`.** Both profiles rendered and decoded the **38-frame Reaction excerpt [MEASURED]** cold and warm. The production profile was **4.39× faster cold and 8.16× faster warm [MEASURED]** under the observed host load.

## Frozen shot

[shot.json](shot.json) retained SHA-256 `653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f` [MEASURED] before both dispatches. It binds the `E2E-SET` scene, the retained U3 spring baseline and its actions, the `CINE E · Reaction` camera over frames **241–278 [TARGET]**, the original camera cuts for the optional **288-frame [TARGET]** take, **1920 × 1080 at 24 fps [TARGET]**, sRGB/AgX and the same H.264/AAC settings and retained audio on both arms.

| Input | SHA-256 and status |
|---|---|
| `components/studio/pilot/pilot/evidence/u3/receipt.json` | `aaee7661eb54482590b709531848d384494b4768cc05615ab8bb262b8d08992f` [MEASURED]. The local record pins the retained `PASS_U3_REPLAY` evidence. |
| `components/studio/pilot/pilot/evidence/u3/takes.json` | `733295a579ec8fcdac5987d2436761fff3b997c837aff5aba1f03ae6f4793873` [MEASURED]. The `baseline_spring` operand supplies the audio. |
| `pilot/evidence/u3/out/replay-1202b/receipt.json` in the retained pilot checkout | `47f40d9e09a51b65461c500299619b1fa9b62d5feacb6fa0a55b97e9e4680888` [MEASURED]. Verified against the worktree receipt. |
| `cold-a/baseline-verified.json`, relative to the retained receipt | `29f9bcf5cc4cd8f3248845f7948e1de3d5a608b96f30b7b2532b98c6d18a510e` [MEASURED]. Binds scene and curve output `9c6f64a261e487de8d5eb2161e4db75d1c6735a495440ad0d66bb1b77cbf4f74` [CITED]. |
| `cold-a/baseline.blend`, relative to the retained receipt | `1ebf7cd2ecdf48a2718f1ed2170b9d817802920e9617dbdae7222bb5015f8d68` [MEASURED]. |
| `cold-a/take.mp4`, relative to the retained receipt | `8a160f71a872c4e30aa3fb555cc47518d7bc4818594be942214f1a26ce13bf94` [MEASURED]. |

## Arm results

This table uses the frozen Reaction excerpt and the current code and binary digests. Earlier smoke receipts remain historical evidence.

| Profile | Engine and device | Cold | Warm |
|---|---|---|---|
| `gate-det` | Retained `BLENDER_EEVEE`, CPU, `llvmpipe`, denoiser off and `OMP_NUM_THREADS=1` [MEASURED]. | **1,436.444 s** launch through encode. **907.228 wall s per decoded s**. Load **0.076 s**, render **1,426.765 s**, denoise **0 s**, PNG writes **5.419 s**, encode **2.079 s**, peak RSS **2,163,168 KiB** and peak render scope **2,265,604,096 bytes [MEASURED]**. [Cold receipt](runs/reaction/gate-det/cold/receipt.json) | **1,317.237 s** launch through encode. **831.939 wall s per decoded s**. Load **0.077 s**, render **1,306.805 s**, denoise **0 s**, PNG writes **5.314 s**, encode **2.820 s**, peak RSS **2,218,600 KiB** and peak render scope **2,332,684,288 bytes [MEASURED]**. [Warm receipt](runs/reaction/gate-det/warm/receipt.json) |
| `prod-gpu` | Headless Cycles, `CUDA`, `GPU`, NVIDIA GB10 enabled and CPU device disabled [MEASURED configuration]. Blender reported `oidn_available: false` and `denoiser: OFF` [MEASURED]. | **327.458 s** launch through encode. **206.816 wall s per decoded s**. Load **0.060 s**, render **307.654 s**, denoise **0 s**, PNG writes **12.006 s**, encode **4.872 s**, peak RSS **1,865,844 KiB** and peak render scope **2,430,324,736 bytes [MEASURED]**. [Cold receipt](runs/reaction/prod-gpu/cold/receipt.json) | **161.482 s** launch through encode. **101.988 wall s per decoded s**. Load **0.190 s**, render **140.533 s**, denoise **0 s**, PNG writes **11.629 s**, encode **4.803 s**, peak RSS **1,201,760 KiB** and peak render scope **1,241,120,768 bytes [MEASURED]**. [Warm receipt](runs/reaction/prod-gpu/warm/receipt.json) |

All clips decoded to **1.583333 s [MEASURED]**. Cold and warm CPU clips have identical MP4 and per-frame decoded RGB hashes. The cold GPU arm compiled the CUDA kernel. The warm arm reused the verified kernel bytes after a context-allocation hold on its first launch. The GPU clips share decoded audio and cadence and have different decoded RGB hashes. The blind uses the cold pair. GPU and cold CPU trials overlapped in independently measured scopes. These timings describe the observed host load. [Warm launch hold](runs/warm-recovery/prior-warm-attempt-1/hold.json) · [Warm recovery receipt](runs/warm-recovery/receipt.json)

One attempt read the NVIDIA device nodes and failed CUDA preflight at `cuDevicePrimaryCtxRetain` with CUDA status **2 [MEASURED]**. The scope peaked at **36,966,400 bytes [MEASURED]**, with **0 max, OOM or OOM-kill events [MEASURED]**. GPU free memory was **AUSENTE** on that attempt. Another attempt read **39,529,525,248 free CUDA bytes [MEASURED]** and failed creating the render context. Its scope peaked at **718,831,616 bytes** and **729,684 KiB RSS**, with **0 max, OOM or OOM-kill events [MEASURED]**. The kernel journal reported NVIDIA graphics-context buffer allocation errors. The underlying driver cause is **AUSENTE — no inventar**. [Preflight hold](runs/pre-fix-invoke-reaction/prod-gpu/cold/hold.json) · [Context creation hold](runs/reaction-gpu-retry/prod-gpu/cold/hold.json)

Earlier diagnostics recorded `cuInit` status **304 [MEASURED]** before the sandbox mounted NVIDIA topology files. The hash-guarded Cycles overlay compiled `sm_121`. The earlier diagnostic rendered frame **241 [MEASURED]** on the GPU with **48/48 samples [MEASURED]** and failed on frame **242 [MEASURED]**. The earlier bound run recorded CUDA allocation failure as `HOLD_SCOPE` with **0 max or OOM events [MEASURED]**. Its original receipt is retained. [Initial CUDA hold](runs/cuda-initial/prod-gpu/cold/hold.json) · [CUDA device hold](runs/cuda-device/prod-gpu/cold/hold.json) · [Overlay hold](runs/cuda-overlay-probe/prod-gpu/cold/hold.json) · [Earlier bound hold](runs/pre-fix-reaction/prod-gpu/cold/hold.json)

The earlier unset-profile CPU receipt `264dfa0d7b64b17ffe76c2c58ecf87ee2ce5c1ffff8911d7f343dc20af532dba` [CITED] recorded `PASS_GATE_DET_REFERENCE_PIXELS` on the existing smoke excerpt. [Earlier default receipt](runs/default-gate-det-smoke/gate-det/cold/receipt.json) · [U3 pixel comparison](runs/default-gate-det-smoke/gate-det/cold/reference-pixels.json)

The current cold CPU run matched every retained U3 decoded RGB frame in the **38-frame excerpt [MEASURED]**. The CUDA diagnostic rendered frames **241–278 [MEASURED]** in one persistent session. The initial verifier mistook Cycles' CPU helper initialization for a fallback. The revised predicate found CUDA occupancy, **48/48 samples [MEASURED]** and NVIDIA device handles throughout the actual render. A planted explicit CPU fallback failed with `HOLD_DEVICE`. Diagnostics are excluded from the timing table. [Current CPU reference comparison](runs/reaction/gate-det/cold/reference-pixels.json) · [Diagnostic CUDA hold](runs/pre-fix-device-log/prod-gpu/cold/hold.json)

## Offline blind and image differences

The reopened analysis recorded RGB differences in all **38 frames [MEASURED]** per iteration. Mean absolute RGB8 differences were **11.411 cold and 11.410 warm [MEASURED]**. The highest difference between corresponding adjacent-frame RGB changes was at source frame **255**, timecode **00:00:10:14 [MEASURED]**, at **8.888 cold and 8.891 warm [MEASURED]**. [Per-frame analysis](runs/reaction/pixel-differences.json)

`blind/clip-a.mp4` and `blind/clip-b.mp4` reopen with matching audio and cadence, scrubbed metadata and the frozen display tags. The private `blind/labels.json` key and its bound `blind/offline-preparation.json` receipt are retained locally under Git ignore rules, both mode **0600 [MEASURED]**. Prior Git history contains the preparation receipt and reveals the original mapping to readers with access to that revision. REA visibility and operator preference are **AUSENTE — no inventar**.

## Checks and custody

| Check | Exit [MEASURED] | Result |
|---|---:|---|
| `ab/render.py package reaction` | 0 | `PASS_AB_PACKAGE reaction` |
| `ab/check.sh positive` | 0 | `PASS_AB_GPU reaction and paired smoke`. Verified the complete package, then rendered and checked **3 frames per profile [MEASURED]**. |
| `ab/check.sh negative cpu-fallback` | 1 | `HOLD_DEVICE` on a CPU substitution in the CUDA receipt. |
| `ab/check.sh negative pair-divergence` | 1 | `HOLD_PAIR` on each of the wrong-camera and decoded-frame-count substitutions. |
| `ab/check.sh negative color-substitution` | 1 | `HOLD_COLOR` on a substituted view transform. |
| `ab/check.sh negative default-changed` | 1 | `HOLD_GATE_DET_DRIFT` on a changed CPU thread setting after live default verification. |
| The same controls without the `negative` prefix | 1 | The same mutation-specific `HOLD_*` diagnostics. |
| `ab/check.sh bad` | 2 | Usage |
| Negative wrapper with simulated invalid results | 3 | Rejected insufficient RAM, scope failures, timeout, unverified baseline, incomplete pair rejection and invalid status or stderr. |
| Scoped profile and syntax checks | 0 | `PASS_PROFILE_DEFAULTS_AND_SYNTAX` |

The dispatch defaults to `gate-det`. Explicit `--profile prod-gpu` or `VP_RENDER_PROFILE=prod-gpu` selects production. Each media command enters its own scope with **6 GiB high, 8 GiB max, zero swap, CPU affinity 0–15 and 20 GiB available RAM [TARGET]**. Verification re-decodes both arms and validates frame and timecoded temporal differences in `pixel-differences.json`. It reopens `blind/offline-preparation.json`, the neutral `clip-a.mp4` and `clip-b.mp4`, and the private `labels.json` key of mode `0600` [TARGET].

`ab/runs/.gitignore` uses the following rules for heavy outputs, private bindings and scratch files. The exceptions retain the diagnostic hold receipts cited above. [Ignore rules](runs/.gitignore)

```gitignore
*.mp4
*.png
*.rgb
*.log
*.strace
*.h
*.cubin
**/labels.json
**/offline-preparation.json
**/job.json
**/blender.json
**/cuda-cache/
smoke-*/
/qualification-smoke/
/cuda-*/
!/cuda-device/
!/cuda-initial/
!/cuda-overlay-probe/
/pre-fix-*/
!/pre-fix-device-log/
!/pre-fix-invoke-reaction/
!/pre-fix-reaction/
.*/
.lock
```

Full regression byte identity across Studio entry points, full-take timings, GPU EEVEE and NVENC are **AUSENTE — no inventar**. The worktree was clean before these repairs. This unit's evidence is scoped to the frozen Reaction shot and the named controls.

Carbon findings `F4` through `F7` remain assigned to Sol for the next regeneration.
