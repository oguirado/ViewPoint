# A5B · LOWSPP_OIDN_BLIND

**HOLD_SCREEN.** The repaired cold bypass clears every metric in the sealed A/A envelope. All OIDN arms still fail the frozen SSIM floor. Retain the A2 **48-sample [CITED] Cycles CUDA** profile for this shot. The independent A4 EEVEE comparison remains staged with offline REA evidence. Full visibility and operator preference are **PENDING_REA_FULL** and **PENDING_OPERATOR_BLIND**.

## Reference envelope and bypass

All measurements cover Reaction frames **241–278**, **1920 × 1080** at **24 fps [MEASURED]**. `ab/shot.json` SHA-256 is `653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f` [MEASURED]. The unchanged packed scene is `1ebf7cd2ecdf48a2718f1ed2170b9d817802920e9617dbdae7222bb5015f8d68` [MEASURED], bound to `PASS_U3_REPLAY` receipt `47f40d9e09a51b65461c500299619b1fa9b62d5feacb6fa0a55b97e9e4680888` [CITED]. [Shot binding](../shot.json) · [A5 implementation and prior hold](../a5/RESULT.md)

| Independent cold capture | Receipt SHA-256 [MEASURED] |
|---|---|
| Retained A2 | `bc5413028dd3ef212285bac45d4374e708635419b484b6d87331c25a025885d5` · [Receipt](../runs/reaction/prod-gpu/cold/receipt.json) |
| Retained A5 native replay | `c49eb4f06f3deaee9e342274a01f8932cad7ea420848c85ee0b7927b21cbecf3` · [Receipt](../a5/runs/reaction/aa/prod-gpu/cold/receipt.json) |
| Fresh A5B native replay | `18c39899cc0246df45313e8dd5dcf67751524dc3127e65c0a9bf54ad803f5652` · [Receipt](runs/ref-03/prod-gpu/cold/receipt.json) · [Capture clock](runs/ref-03/capture.json) |

The captures have separate cgroups, cold kernel compilation, matching scene, job, binaries, CUDA configuration and device settings. Each of the **three pairs [MEASURED]** was measured across the complete excerpt. The first frame supplies spatial metrics and the following **37 transitions [MEASURED]** supply temporal metrics. The envelope uses the lowest pair SSIM and the highest pair errors per metric. It was sealed before the bypass and denoised comparisons. The envelope SHA-256 is `75556c21e326a1ebb9b1d6b46b3c7604f6a93276623f146086b91a873ba1e315`, preregistration SHA-256 is `4ac70389f21f2f40a4fe83e77a336c19de4886d35897e1138094a6456c2b89c2` and comparison-start SHA-256 is `f6d8ab318cb84c005e53dbabd6f001d803fd437f1b6d705b4e989662a354f7af` [MEASURED]. [All pairwise observations](runs/envelope.json) · [Frozen screen](prereg.json) · [Comparison start](runs/comparison-start.json)

The envelope seal, comparison start, repaired control measurement and repaired screen measurement are ordered at `1796502359902811333`, `1796502359907333428`, `1796503689252579937` and `1796503814478003374` Unix nanoseconds [MEASURED]. The repaired arm captures follow the repaired control file seal. [Envelope](runs/envelope.json) · [Repaired control](runs/ocio-repair/control.json) · [Repaired screen](runs/ocio-repair/screen.json)

| Metric | A/A envelope [MEASURED] | Legacy cold bypass [MEASURED] | Repaired cold bypass [MEASURED] |
|---|---:|---:|---:|
| SSIM minimum | ≥ 0.985611 | 0.985723 | 0.985676 |
| SSIM mean | ≥ 0.989173 | **0.989125** | 0.989187 |
| RGB8 MAE maximum | ≤ 1.501412 | **1.503822** | 1.495611 |
| RGB8 MAE mean | ≤ 1.181170 | **1.185095** | 1.180127 |
| Temporal RGB8 MAE maximum | ≤ 2.147077 | 2.146443 | 2.138547 |
| Temporal RGB8 MAE mean | ≤ 1.610400 | **1.614458** | 1.609987 |
| Spatial tile MAE maximum | ≤ 2.488264 | 2.438326 | 2.459252 |
| Temporal tile MAE maximum | ≤ 3.468943 | 3.456343 | 3.425085 |

The largest legacy relative miss was **0.332% [MEASURED]** on mean RGB8 MAE. Spatial MAE peaked at frame **256 [MEASURED]**, temporal MAE at **255 [MEASURED]** and the lowest SSIM occurred at **252 [MEASURED]**. The highest-error spatial tile at each of those frames covered `x=[1440,1680), y=[720,900)` in top-left delivery coordinates [MEASURED]. The cold control reads scene-linear EXR → float PFM → AgX/sRGB PNG → A2 encode, with the OIDN filter bypassed. The retained capture receipt SHA-256 is `c4b63862d28136aa14224022e356e5f2b1238a71823ca65f962c20f2a3ac76ea` and the preserved legacy measurement SHA-256 is `493df10bd0c7de8b87c8e8075b850e63d62859f9d5ceb29161c690543227a3a0` [MEASURED]. [Cold bypass receipt](../a5/runs/reaction/control48-cold/cold/receipt.json) · [Legacy frame and tile observations](runs/control.json)

The legacy PFM compositor connected the float input directly to Composite. The retained scene routes through an unclamped, opaque Blender Mix with factor **0.8600000143 [MEASURED]**. Comparing the legacy bypass with the same capture’s native Blender save located **98 changed RGB8 channel values, each differing by one level, over 38 frames [MEASURED]** before encoding. With the pinned H.264 encode, those operands had a mean decoded RGB8 MAE of **0.929857 [MEASURED]**. The native encode passed the envelope. The diagnosis SHA-256 is `536e3c186754b40c8632e3c0e073939d53cb8e6778727017e962bc97b4aac3aa` [MEASURED]. [Same-render diagnosis](runs/color-diagnosis/receipt.json)

The repaired Blender worker reads the pinned opaque PFM into both inputs of the retained Mix before `Render Result.save_render`. This preserves the intended linear color and reproduces the retained floating-point operation. The save reads back the source view and dither settings. The repaired bypass encodes to the exact native movie SHA-256 `94fed6ec59286b4e4921919600ebb9f3e341c4154775349141213350ef2f230e` and records `PASS_CONTROL` [MEASURED]. Repaired measurement and execution receipt hashes are `d2ca155d5288e648a41418ff61a163d93524d7ebf4baa337d4615a5bf1915db1` and `953fdb08b357b4f0a72c2b91cbb574a6440ab206b12093031f74e9475be4824a` [MEASURED]. The display and encode scopes record **6 GiB MemoryHigh, 8 GiB MemoryMax, zero swap and CPUs 0–15 [MEASURED]**. Their MemAvailable readbacks exceed the **20 GiB [TARGET]** admission floor. [Repair worker](ocio.py) · [Repaired measurement](runs/ocio-repair/control.json) · [Repaired execution receipt](runs/ocio-repair/control/receipt.json)

## Gross-defect screen

The read-only preregistration allows **0.12 absolute SSIM [TARGET]** below the measured envelope to accommodate smoothing, yielding a floor of **0.865611 [TARGET]**. It allows **five times [TARGET]** the envelope's maximum temporal residual, yielding **10.735383 RGB8 MAE [TARGET]**. The spatial controls use an **8 × 6 [TARGET]** tile grid, flag near-black tiles in lit reference regions and flag clusters of unusually bright isolated impulses relative to neighbours and the reference. The PFM check rejects any nonfinite sample before display conversion. The screen was applied to the warm arm used for prospective deployment. Cold and warm device and path receipts were both reopened. [Frozen rules and derivation](prereg.json) · [A5 pass renderer](../a5/render_passes.py) · [A5 PFM and OIDN code](../a5/denoise.py)

| OIDN samples [CITED] | Legacy SSIM minimum [MEASURED] | Repaired SSIM minimum [MEASURED] | Repaired peak temporal MAE [MEASURED] | Repaired SSIM failure frames [MEASURED] | Repaired PFM/tile failures [MEASURED] |
|---:|---:|---:|---:|---|---:|
| 4 | 0.820893 | 0.820831 | 6.405492 | 255–263 | 0 |
| 8 | 0.823134 | 0.823143 | 6.235909 | 255–263 | 0 |
| 16 | 0.824985 | 0.824968 | 6.111027 | 255–263 | 0 |

All arms recorded native `NVIDIA GB10`, `Type: CUDA` and `device=CUDA` for OIDN and CUDA device handles for Cycles on the full frame roster. Repair uses the same scene-linear filtered PFM bytes with the same display path as the repaired bypass. The legacy screen receipt is `223d7305f012c65ad4bf3db9b04cf4678ed78938337c471989283922dc5eab07` and the repaired screen receipt is `63f5081b11be2ab2f1f9349c896a7ec33bdb1168bea13305c9dfb0d7888ad48c` [MEASURED]. The repaired screen binds each arm’s input timing and device receipts plus the new display and encode receipt. All arms cleared the temporal and tile predicates. The frozen SSIM failures hold OIDN staging and leave visibility undecided. [Legacy screen](runs/screen.json) · [Repaired screen](runs/ocio-repair/screen.json)

| OIDN samples [CITED] | Repaired display s [MEASURED] | Repaired encode s [MEASURED] | Repaired execution receipt SHA-256 [MEASURED] |
|---:|---:|---:|---|
| 4 | 9.964 | 2.113 | `2cd7441e24a4933f261d7e9e1d8d1670648e401e1c3a52e86c75a3f8f9eb550c` · [Receipt](runs/ocio-repair/arm-4/receipt.json) |
| 8 | 9.252 | 2.256 | `d9be470ebd762515984653ba5f80e3f615d088fe6b5c355a7cb7a41df0078795` · [Receipt](runs/ocio-repair/arm-8/receipt.json) |
| 16 | 8.795 | 2.310 | `be0a7a18cf3fe639042bd62a38dc7e3b491644bcfebb7a2624f8195f79fa5ed6` · [Receipt](runs/ocio-repair/arm-16/receipt.json) |

## Staged EEVEE comparison

The independently retained A4 cold GPU and CPU operands resolve to the original A4 delivery and full CPU replay evidence. Their receipt pins are `fe66a39517d033f955c284c678c4b2770c5a0b4e4766e2d3680c83addd2b7b18` and `9a02d6df49c1fb1b548c212136c2fc74254db0ab771af01bad750b70cded71f5` [MEASURED]. A4's existing status is `HOLD_QUALITY`. [A4 result](../a4/RESULT.md) · [CPU replay](../a4/runs/reaction/cpu-replay/replay.json) · [GPU receipt](../a4/runs/reaction/gpu/cold/receipt.json) · [CPU receipt](../a4/runs/reaction/cpu-replay/cpu/cold/receipt.json)

`ab/a5b/blind/pair-1/A.mp4` and `ab/a5b/blind/pair-1/B.mp4` use a randomized assignment. The key stays at `ab/a5b/runs/pair-key.json` with mode **0600 [MEASURED]**, outside Git eligibility under the `/runs/` line in `ab/a5b/.gitignore`. REA addresses delivery ordinals, so each clip has a common silent black lead-in of **240 frames [MEASURED]** and preserves the exact decoded video and PCM of the **38-frame [MEASURED]** excerpt. The inspection used headless decode and metadata checks. Both clips stayed undisplayed. [Ignore rule](.gitignore) · [Neutral question](questions.json)

The accepted REA CLI at `faacc4959d83f88d1e58c45f1ac8501ed88b2312` [MEASURED] ran in quick mode with **frames 241–278, crop 0,0,1920,1080 and speed 1/1 [MEASURED]**, audio on and the approved neutral question. It returned **rc 3 [MEASURED]**, `incomplete` with `unknown/full_required`. All **38 frames [MEASURED]** differed, with **35,738,898 changed pixels and an absolute RGB difference sum of 138,747,880 [MEASURED]**. The receipt is `daaa28d947cd852dc3fc10d2a379549e68567a82d9731bfd5b4e4003c441476b` and echoes the staged media hashes `93f577f1421748a082d209b9e90f67314ebe766a7f8f43f346eb008f29d8faaa` and `13fa393b05d23b16a3d995af998fd9138e17505c29698aa3bca134fece591440` in input order [MEASURED]. Full visibility and an operator verdict are **AUSENTE — no inventar**. [Handoff](~/Documentos/construct-rescate/build/rea/out/fb3d-cli-smoke-1205/HANDOFF_3D_CLI.md) · [Raw REA receipt](runs/rea/pair-1.receipt.json) · [Receipt binding](runs/blind-receipts.json)

## Cost and production profile

Timings cover launch through encode and are divided by decoded footage duration. A5 supplies validated cold and warm pass/OIDN measurements, including any timed device retry. The full repaired cold/warm timing is **AUSENTE — no inventar**. The repair measured display and encode separately on retained PFM inputs. The EEVEE timings are A4's full replays. Host loads differed across trials. [A5 timing diagnostic](../a5/runs/reaction/timing-diagnostic.json) · [A4 comparison](../a4/runs/reaction/comparison.json)

| Arm | Cold wall s / footage s [MEASURED] | Warm wall s / footage s [MEASURED] | Timing receipts |
|---|---:|---:|---|
| A2 Cycles CUDA 48 samples, denoise off | 206.82 | 101.99 | [Cold](../runs/reaction/prod-gpu/cold/receipt.json) · [Warm](../runs/reaction/prod-gpu/warm/receipt.json) |
| Cycles CUDA 4 samples + CUDA OIDN | 138.20 | 41.21 | [Cold](../a5/runs/reaction/cuda-4/cold/receipt.json) · [Warm](../a5/runs/reaction/cuda-4/warm/receipt.json) |
| Cycles CUDA 8 samples + CUDA OIDN | 139.22 | 44.42 | [Cold](../a5/runs/reaction/cuda-8/cold/receipt.json) · [Warm](../a5/runs/reaction/cuda-8/warm/receipt.json) |
| Cycles CUDA 16 samples + CUDA OIDN | 143.69 | 58.80 | [Cold](../a5/runs/reaction/cuda-16/cold/receipt.json) · [Warm](../a5/runs/reaction/cuda-16/warm/receipt.json) |
| A4 EEVEE CPU llvmpipe | 767.36 | 867.36 | [Cold](../a4/runs/reaction/cpu-replay/cpu/cold/receipt.json) · [Warm](../a4/runs/reaction/cpu-replay/cpu/warm/receipt.json) |
| A4 EEVEE GPU GB10 | 37.41 | 39.98 | [Cold](../a4/runs/reaction/gpu/cold/receipt.json) · [Warm](../a4/runs/reaction/gpu/warm/receipt.json) |

A2 is the recommended profile for this shot. The EEVEE GPU cost makes it a candidate for the pending visual decision, and the OIDN arms remain held by the frozen screen. [A2 result](../RESULT.md) · [Repaired screen](runs/ocio-repair/screen.json)

## Checks

| Invocation | Exit [MEASURED] | Observed result |
|---|---:|---|
| `ab/a5b/check.sh positive` | 1 | `PASS_CONTROL`, `PASS_OIDN_CUDA_AND_SCREEN_EVIDENCE`, `PASS_BLIND_AND_REA_QUICK_BINDINGS`, `HOLD_SCREEN` |
| `ab/a5b/check.sh envelope-n1` | 1 | `HOLD_FLOOR` |
| `ab/a5b/check.sh prereg-after` | 1 | `HOLD_PREREG` |
| `ab/a5b/check.sh cpu-denoise` | 1 | `HOLD_DEVICE` |
| `ab/a5b/check.sh label-leak` | 1 | `HOLD_LABEL_EXPOSED` |
| `ab/a5b/check.sh invalid` | 2 | Usage |

The A2, A3, A4 and A5 check scripts retained their preflight digests [MEASURED]. This round reopened the applicable upstream evidence and ran the A5B authority and controls. Fresh executions of the upstream check scripts and independent DeepSeek execution for this round are **AUSENTE — no inventar**. The review-pack and test-dispatch changes belong to `pilot_unit.sh`, outside the A5B write surface. [A5B check](check.sh) · [Evaluation](evaluate.py) · [Blind custody and quick review](blind.py)

## Application of PapersFast

| Claim | A5B decision and evidence |
|---|---|
| FA-0001 C1, C9–C10 and FA-0006 C1, C3–C8 | Keep the preregistration, legacy measurements and failed repair attempt under their original identities. Require the exact-native bypass comparison and the frozen screen before considering an OIDN blind. The current unit disposition follows the reproduced `HOLD_SCREEN`. [Preregistration](prereg.json) · [Repaired control](runs/ocio-repair/control.json) · [Repaired screen](runs/ocio-repair/screen.json) |
| FA-0019 C1 and FA-0005 C1–C4 | Reopen the EEVEE blind independently of the OIDN screening result. The positive check reports CUDA, screen and sealed pair binding checks even when the candidate is held. [Evaluation](evaluate.py) · [Blind receipts](runs/blind-receipts.json) |
| FA-0030 C1–C4 | Use the frozen metrics to screen candidates. Bind offline REA evidence to the exact neutral EEVEE media and retain separate full-visibility and operator-preference statuses. [Bound quick receipt](runs/rea/pair-1.receipt.json) |
| FA-0037 C13, C15 | The same-render diagnosis and repaired display comparison connect the frozen acceptance rules to the changed compositor operation and its measured effect. [Diagnosis](runs/color-diagnosis/receipt.json) · [Worker](ocio.py) |
