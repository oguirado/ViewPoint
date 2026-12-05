# A3 · GPU_SPEED_QUALITY

**`HOLD_QUALITY`.** EEVEE on NVIDIA GB10 was the fastest measured renderer. Every completed alternative missed the frozen quality limits, so the arm selection remains empty and the A/B pair is **AUSENTE — no inventar**. Sweep launch through the selection receipt took approximately 20 min 22 s [MEASURED]. [Selection receipt](runs/reaction/selection.json)

## Binding and decision rule

The frozen [Reaction shot](../shot.json) uses `CINE E · Reaction`, frames 241–278 at 1920 × 1080 and 24 fps [TARGET]. All arms use the retained source action, sRGB/AgX, and the same H.264/AAC settings. The accepted [A2](../RESULT.md) cold `prod-gpu` clip is the quality reference. A2 measured 206.816 cold and 101.988 warm wall seconds per decoded second [MEASURED], with CUDA on NVIDIA GB10 and denoising off.

[Preregistration](prereg.json) · SHA-256 `4757785d6a148b27f8bac9fea96d4b6f48f30fb5f29016911619724aef13568b` [MEASURED]. The disk mtime precedes the sweep start in [start.json](runs/reaction/start.json). The primary candidate is `cuda-24-adaptive`. Both captures must reach SSIM minimum 0.985 and mean 0.990, RGB8 MAE maximum 2.5 and mean 2.0, and temporal RGB8 MAE maximum 2.0 and mean 1.5 [TARGET]. FFmpeg SSIM uses decoded YUV. The temporal metric is the mean absolute difference between the two clips' adjacent-frame RGB8 deltas.

The ranking uses the lowest warm cost among qualifying candidates faster than the same-sweep fixed budget, with cold cost as the tiebreaker. A cold trial starts with an empty arm cache. A warm trial starts a fresh Blender process and reuses the arm cache. CUDA arms enable Blender's persistent scene data across frames. The scope readbacks record 6 GiB MemoryHigh, 8 GiB MemoryMax, zero swap, CPU affinity 0–15, and admission at 20 GiB MemAvailable or above [TARGET].

## Device qualification

- **Cycles CUDA.** Blender reported NVIDIA GB10 with the CPU device disabled. CUDA handle and positive occupancy evidence is recorded for every completed frame. The first two 12-sample launches [MEASURED] hit CUDA context allocation errors. The retained failure recorded 49,782,599,680 CUDA free bytes and zero scope OOM events [MEASURED]. The driver cause is **AUSENTE — no inventar**. [Context hold](runs/reaction/cuda-12-adaptive/cold-context-recovery-hold/hold.json)
- **Denoiser.** `cuda-12-oidn` exited `HOLD_DENOISER` before producing media. Blender 4.0.2 [MEASURED] rejected both built-in Cycles denoiser enums. The compositor Denoise node returned the same bytes as its direct control. No Open Image Denoise library was found in the system loader cache. [Arm receipt](runs/reaction/cuda-12-oidn/cold/hold.json) · [Denoiser capability readback](runs/capabilities/denoisers.txt) · [Compositor probe](runs/capabilities/compositor.log)
- **EEVEE.** Blender's help lists OpenGL as its sole graphics backend. Both headless EGL runs reported `NVIDIA GB10/PCIe`, `OPENGL`, and the NVIDIA and DRM render handles on every completed frame. [Backend options](runs/capabilities/blender-help.txt) · [Cold receipt](runs/reaction/eevee-gpu/cold/receipt.json) · [Warm receipt](runs/reaction/eevee-gpu/warm/receipt.json)

## Cost

Wall time includes launch, render, PNG writes and encode. The denominator is 1.583333 decoded footage seconds [MEASURED] per completed trial. Each receipt records all load averages at start and end.

| Arm and phase | Wall s / decoded s [MEASURED] | Peak RSS KiB [MEASURED] | Host load average, 1 min start → end [MEASURED] |
|---|---:|---:|---:|
| [CUDA 24 adaptive cold](runs/reaction/cuda-24-adaptive/cold/receipt.json) | 147.435 | 1,872,124 | 34.36 → 22.39 |
| [CUDA 24 adaptive warm](runs/reaction/cuda-24-adaptive/warm/receipt.json) | 50.297 | 1,293,648 | 22.39 → 16.74 |
| [CUDA 12 adaptive cold](runs/reaction/cuda-12-adaptive/cold/receipt.json) | 134.226 | 1,864,476 | 17.69 → 17.31 |
| [CUDA 12 adaptive warm](runs/reaction/cuda-12-adaptive/warm/receipt.json) | 38.099 | 1,326,540 | 17.92 → 25.20 |
| [CUDA 48 fixed cold](runs/reaction/cuda-48-fixed/cold/receipt.json) | 189.129 | 1,864,144 | 16.13 → 27.35 |
| [CUDA 48 fixed warm](runs/reaction/cuda-48-fixed/warm/receipt.json) | 89.592 | 1,221,320 | 26.44 → 21.29 |
| [EEVEE GPU cold](runs/reaction/eevee-gpu/cold/receipt.json) | **32.057** | 1,259,276 | 21.50 → 21.07 |
| [EEVEE GPU warm](runs/reaction/eevee-gpu/warm/receipt.json) | **27.897** | 1,170,532 | 21.07 → 18.60 |

## Decoded quality

Each completed trial has 38 spatial measurements and 37 adjacent-frame measurements [MEASURED]. The OIDN arm produced no media. Its timings and quality measurements are **AUSENTE — no inventar**.

| Arm and phase | SSIM min / mean [MEASURED] | RGB8 MAE min / mean / max [MEASURED] | Temporal RGB8 MAE min / mean / max [MEASURED] |
|---|---:|---:|---:|
| [CUDA 24 adaptive cold](runs/reaction/cuda-24-adaptive/cold/metrics.json) | 0.809582 / 0.851590 | 4.044 / 5.482 / 7.150 | 2.350 / 4.494 / 8.069 |
| [CUDA 24 adaptive warm](runs/reaction/cuda-24-adaptive/warm/metrics.json) | 0.809556 / 0.851597 | 4.045 / 5.482 / 7.151 | 2.345 / 4.494 / 8.068 |
| [CUDA 12 adaptive cold](runs/reaction/cuda-12-adaptive/cold/metrics.json) | 0.631616 / 0.703908 | 6.520 / 9.781 / 13.469 | 3.370 / 6.845 / 14.404 |
| [CUDA 12 adaptive warm](runs/reaction/cuda-12-adaptive/warm/metrics.json) | 0.631669 / 0.703907 | 6.521 / 9.780 / 13.466 | 3.371 / 6.845 / 14.404 |
| [CUDA 48 fixed cold](runs/reaction/cuda-48-fixed/cold/metrics.json) | 0.985628 / 0.989139 | 0.583 / 1.184 / 1.496 | 1.070 / 1.612 / 2.137 |
| [CUDA 48 fixed warm](runs/reaction/cuda-48-fixed/warm/metrics.json) | 0.985673 / 0.989240 | 0.577 / 1.175 / 1.495 | 1.063 / 1.605 / 2.127 |
| [EEVEE GPU cold](runs/reaction/eevee-gpu/cold/metrics.json) | 0.797563 / 0.855693 | 8.948 / 11.399 / 12.783 | 2.916 / 5.406 / 8.894 |
| [EEVEE GPU warm](runs/reaction/eevee-gpu/warm/metrics.json) | 0.797563 / 0.855693 | 8.948 / 11.399 / 12.783 | 2.916 / 5.406 / 8.894 |

The preregistration also rejected A2's own cold/warm pair. A2 warm against A2 cold measured 0.989215 mean SSIM and 1.609 mean / 2.129 max temporal RGB8 MAE [MEASURED]. The frozen limits therefore leave too little headroom for observed same-profile replay variation. The reduced-sample CUDA and EEVEE trials missed the same thresholds by substantially larger margins. [A2 cold/warm comparison](runs/capabilities/a2-cold-warm.json)

## Checks

| Check | Exit [MEASURED] | Result |
|---|---:|---|
| `ab/a3/check.sh positive` | 1 | `HOLD_QUALITY` after verifying the arm, device and metrics receipts. Chosen-arm smoke is **AUSENTE — no inventar**. |
| `negative prereg-after` | 1 | `HOLD_PREREG` |
| `negative cpu-arm` | 1 | `HOLD_DEVICE` |
| `negative partial-metrics` | 1 | `HOLD_COVERAGE` |
| `negative label-leak` | 1 | `HOLD_LABEL_EXPOSED` |
| Bad usage | 2 | Usage |
| `ab/render.py verify reaction` | 0 | `PASS_AB_VERIFY reaction` on an isolated copy of the A2 scratch data |
| `ab/check.sh positive` | 0 | `PASS_AB_GPU reaction and paired smoke` using the original check with isolated scratch. Both profiles rendered and verified 3 smoke frames [MEASURED]. |

[A3 positive log](runs/check-positive.log) · [A3 negative log](runs/check-controls.log) · [A2 positive log](runs/a2-positive.log)

## Local evidence and custody

The `.gitignore` line `/runs/` excludes all renders, device logs, metrics, and private comparison artifacts from Git. A local fixture verified random assignment, the private key's `0600` mode [MEASURED] and byte binding. REA visible verdict and operator preference are **AUSENTE — no inventar**.
