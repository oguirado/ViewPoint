# A5 · CYCLES_LOWSPP_OIDN

**`HOLD_COLOR`.** The undenoised bypass control exceeded the frozen A/A limits. The timing sweep completed, and the blind remains held.

## Inputs and preregistration

The frozen A2 Reaction binding covers frames **241–278**, **1920 × 1080** at **24 fps [CITED]**. The unchanged `ab/shot.json` has SHA-256 `653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f` [MEASURED]. The source scene is `1ebf7cd2ecdf48a2718f1ed2170b9d817802920e9617dbdae7222bb5015f8d68` [CITED] from `PASS_U3_REPLAY`, receipt `47f40d9e09a51b65461c500299619b1fa9b62d5feacb6fa0a55b97e9e4680888` [CITED]. The retained A2 cold Cycles reference receipt is `bc5413028dd3ef212285bac45d4374e708635419b484b6d87331c25a025885d5`, and its movie SHA-256 is `cdb3812efb14844d2e4ab4cf1ba035b53f3b3b22b5922275a03647f20258a762` [MEASURED]. [Shot](../shot.json) · [A2 reference](../runs/reaction/prod-gpu/cold/receipt.json) · [Fresh A/A rerun](runs/reaction/aa/prod-gpu/cold/receipt.json)

The full **38-frame [MEASURED]** A/A floor was recorded before freezing preregistration. SHA-256 pins are `fbabcc82162deb8501c7dc5c559909e7fce31096661ddf89ccf66b010e02a3e3` for the floor, `f43cedcc83173df2e827fa458c8dc09aac905bc32b697bde0013d50318821a5d` for the read-only preregistration, and `22c6745211cfa5bc4c9c8b3b25e3b8563550aa1cd760de9cabf45fbd6ed05a8d` for the comparison-start record [MEASURED]. The preregistration derives candidate thresholds by subtracting fixed SSIM margins and adding fixed RGB8 MAE margins to the measured floors. It applies the unexpanded floor to the **48-sample [TARGET]** bypass control. [A/A floor](runs/reaction/aa-floor.json) · [Frozen thresholds and derivation](prereg.json) · [Comparison start](runs/reaction/comparison-start.json)

## Rendering and colour

The A5 worker binds the original scene, camera, action, clock and encode settings. It writes full-float scene-linear EXRs for Cycles `Image`, `Denoising Albedo` and `Denoising Normal`, then converts them to float PFM. OIDN receives scene-linear HDR beauty with its albedo and signed normal guides. A Blender compositor feeds the resulting beauty into `Render Result` for the same AgX/sRGB PNG save used in A2, including scene dither. All recorded OIDN invocations use `~/.local/opt/oidn-build/install/bin/oidnDenoise` with `-d cuda --hdr`, `--alb` and `--nrm`, without the `--srgb` option. OIDN **2.5.1** on aarch64, Apache-2.0, has source SHA-256 `e71fd043a70f1cc80e301d1b90df6c1f536098c4dd94baa612742f6db3369c36` [CITED]. [Blender worker](render_passes.py) · [PFM and OIDN pipeline](denoise.py)

An isolated **3-frame [MEASURED]** I/O probe on full-resolution control passes confirmed `NVIDIA GB10`, `Type: CUDA`, and `device=CUDA, version=2.5.1` in every OIDN process [MEASURED]. Its receipt records the full commands, stage order and output hashes. This exercised the external filter and display conversion on the control capture. [Probe evidence](runs/reaction/oidn-pipeline-probe/post/post.json)

`ab/a5/.gitignore` contains `/runs/`. Local run receipts retain exact commands, paths and media hashes under that rule. A staged pair would use neutral files and a private key of mode **0600 [TARGET]**. REA visibility and operator preference are **AUSENTE — no inventar**.

## Colour control · `HOLD_COLOR`

The full cold bypass matched the A/A kernel-cache conditions. It exceeded five of the sealed **38-frame [MEASURED]** limits. The table shows the cold control SHA-256 `eedd27ef42d40109abe761ea6b26813cb835f6eafde50626b4495f2a95622def` and reference values from the frozen floor [MEASURED]. [Cold metrics](runs/reaction/control48-cold/cold/metrics.json) · [Cold receipt](runs/reaction/control48-cold/cold/receipt.json)

| Metric | A/A limit [MEASURED] | Cold control [MEASURED] |
|---|---:|---:|
| SSIM minimum | ≥ 0.985638 | 0.985723 |
| SSIM mean | ≥ 0.9891823 | **0.9891253** |
| RGB8 MAE maximum | ≤ 1.4947849 | **1.5038222** |
| RGB8 MAE mean | ≤ 1.1802401 | **1.1850949** |
| Temporal RGB8 MAE maximum | ≤ 2.1253588 | **2.1464429** |
| Temporal RGB8 MAE mean | ≤ 1.6091477 | **1.6144576** |
| Spatial tile MAE maximum | ≤ 2.4541435 | 2.4383256 |
| Temporal tile MAE maximum | ≤ 3.4689429 | 3.4563426 |

The largest full-frame spatial and temporal errors occurred at source frames **256** and **255 [MEASURED]**, respectively. Their highest-error tile was `x ∈ [1440,1680), y ∈ [720,900)` [MEASURED], in top-left-origin delivery pixels. The receipt gives spatial and temporal regions for every frame. [Frame and region rows](runs/reaction/control48-cold/cold/metrics.json)

The warm bypass also missed the strict A/A limit. Its native PNG encode missed the limit against retained A2 on the same metrics. Within that warm render, the round-trip and native encodes had SSIM minimum **0.992076**, mean RGB8 MAE **0.225153**, and maximum temporal RGB8 MAE **1.105059 [MEASURED]**. These measurements establish the behaviour of that same-render pair. The frozen direct-reference gate remains `HOLD_COLOR`. [Warm bypass](runs/reaction/control48/warm/metrics.json) · [Warm native versus A2](runs/reaction/control48-native/warm/native-vs-a2.json) · [Warm round trip versus native](runs/reaction/control48-native/warm/roundtrip-vs-native.json)

## Cold and warm execution cost

The timing sweep exercises the CUDA render, pass writes, PFM conversion, OIDN, AgX/sRGB PNG output, and A2 encode under the colour hold. Candidate quality metrics and blind staging are **AUSENTE — no inventar**. A cold trial starts with an empty application kernel cache. A warm trial uses a fresh Blender process and the same arm’s populated disk cache. Both enable persistent data within the render process. Every receipt records the start/end load averages, complete phase timings, RSS, effective cgroup limits and per-frame device readbacks.

The initial **16-sample cold [MEASURED]** attempt wrote all passes. At source frame **247 [MEASURED]**, OIDN failed CUDA device initialization with `Error: out of memory`. A fresh cold trial is the cost operand. The runner permits a single retry [TARGET] for that specific report before output creation, preserves its log, and includes the retry in wall time. [Original allocation failure](runs/reaction/cuda-16-oidn-initial-hold/cold/frames/0247/oidn.log)

| Samples | Phase | Wall s / footage s [MEASURED] | Peak RSS KiB [MEASURED] | 1-minute load start → end [MEASURED] | Receipt |
|---:|---|---:|---:|---:|---|
| 4 | Cold | 138.20 | 1,871,688 | 10.33 → 4.80 | [Cold](runs/reaction/cuda-4/cold/receipt.json) |
| 4 | Warm | 41.21 | 1,455,364 | 4.80 → 4.09 | [Warm](runs/reaction/cuda-4/warm/receipt.json) |
| 8 | Cold | 139.22 | 1,871,048 | 4.09 → 6.08 | [Cold](runs/reaction/cuda-8/cold/receipt.json) |
| 8 | Warm | 44.42 | 1,450,332 | 6.08 → 11.78 | [Warm](runs/reaction/cuda-8/warm/receipt.json) |
| 16 | Cold | 143.69 | 1,872,560 | 7.24 → 9.43 | [Cold](runs/reaction/cuda-16/cold/receipt.json) |
| 16 | Warm | 58.80 | 1,427,104 | 9.43 → 12.62 | [Warm](runs/reaction/cuda-16/warm/receipt.json) |

Each trial decoded all **38 frames [MEASURED]** and recorded CUDA device evidence from Cycles and OIDN on every frame. The warm **16-sample** trial recovered from **one [MEASURED]** OIDN device allocation failure within its timed run. The whole timing record has SHA-256 `8aea6e0d39b0212dd0c22d27ff0928eb7bed9e3e4469b9ebd2e9efdfbb190ec9` [MEASURED]. [Timing record](runs/reaction/timing-diagnostic.json)

The fastest warm timing was **41.21 wall s / footage s [MEASURED]** at **4 samples [MEASURED]**. The A2 warm CUDA baseline was **101.99 [MEASURED]**. A3 warm baselines were **89.59** at fixed **48**, **50.30** at adaptive **24**, and **38.10** at adaptive **12 [MEASURED]**. A5’s warm **4-sample** render took **28.36 s**, and postprocessing took **34.47 s [MEASURED]**. OIDN CLI calls accounted for **31.98 s [MEASURED]** of that postprocessing wall time, including per-frame process launch, device initialization and PFM I/O. [A2 comparison](../RESULT.md) · [A3 sweep](../a3/RESULT.md) · [A5 warm receipt](runs/reaction/cuda-4/warm/receipt.json)

## Checks

| Invocation | Exit [MEASURED] | Observed result |
|---|---:|---|
| `ab/a5/check.sh positive` | 1 | `HOLD_COLOR` after reopening the floor and bypass control. Elapsed **20 s [MEASURED]**. |
| `ab/a5/check.sh prereg-after` | 1 | `HOLD_PREREG` |
| `ab/a5/check.sh cpu-denoise` | 1 | `HOLD_DEVICE` |
| `ab/a5/check.sh transform-before-denoise` | 1 | `HOLD_COLOR` |
| `ab/a5/check.sh label-leak` | 1 | `HOLD_LABEL_EXPOSED` |
| `ab/a5/check.sh invalid` | 2 | Usage |
| Scoped timing smoke | 0 | `PASS_A5_TIMING_SMOKE`. The lowest-cost **4-sample** arm reopened **3 frames [MEASURED]** with both CUDA readbacks. [Smoke receipt](runs/reaction/timing-smoke/warm/receipt.json) |
