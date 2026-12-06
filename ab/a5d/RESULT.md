# A5D · OIDN_VS_CONVERGED_REFERENCE

**`PASS_A5D_SCREEN_AND_BOUND_REA_QUICK`.** All guided CUDA OIDN arms cleared the gross-defect screen. A2 fell below the SSIM floor during the Reaction event. The cheapest passing OIDN arm is staged against A2. **`PENDING_REA_FULL` · `PENDING_OPERATOR_BLIND`.**

## Reference and screen

The original A2 Reaction binding covers source frames **241–278**, **1920 × 1080** at **24 fps [CITED]**. The unchanged `ab/shot.json` SHA-256 is `653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f` [MEASURED]. The packed scene SHA-256 is `1ebf7cd2ecdf48a2718f1ed2170b9d817802920e9617dbdae7222bb5015f8d68` [CITED], bound to `PASS_U3_REPLAY` receipt `47f40d9e09a51b65461c500299619b1fa9b62d5feacb6fa0a55b97e9e4680888` [CITED]. [A2 shot](../shot.json) · [A2 production receipt](../runs/reaction/prod-gpu/cold/receipt.json)

The fixed **256-sample [MEASURED]** undenoised reference uses the native AgX/sRGB save and A2 delivery encode. The two shorter, samples-equal cold replays cover **252–269 [MEASURED]**, including A5C's event and its exit transition. Each capture started in its own scope with an empty CUDA cache and recorded native Cycles CUDA readbacks. The A/A envelope takes the lowest SSIM and highest errors across every pair of captures on their common frames. [Reference runner](reference.py) · [Envelope](runs/envelope.json) · [Preregistration](prereg.json)

| Cold capture | Source frames [MEASURED] | Render + encode wall seconds [MEASURED] | Receipt SHA-256 [MEASURED] |
|---|---|---:|---|
| Full reference | 241–278 | 838.21 | [`24902f301bce7ea34f3c5a02dbacfd3d3532909863bb8a3d2e4e0f71a4289236`](runs/reference/01/cold/receipt.json) |
| Short replay | 252–269 | 476.78 | [`d6ef0f5b691e083972e793317c3b330ec8234f9d2bee66ec002febaf5111f02d`](runs/reference/02/cold/receipt.json) |
| Short replay | 252–269 | 483.39 | [`669c43e94259051c43a6cda78eb5624eab3f921334b1eddd993083c0d4136595`](runs/reference/03/cold/receipt.json) |

The envelope measured a minimum SSIM of **0.985249** and a peak temporal error of **1.846135 RGB8 MAE [MEASURED]**. Preregistration applies A5B's **0.12 absolute SSIM margin [CITED]**, yielding a gross-defect floor of **0.865249 [TARGET]**. The temporal ceiling is **five times [CITED]** the worst A/A temporal error plus **2 RGB8 MAE [TARGET]** for smoothing and quantization when replay drift is near zero. The resulting ceiling is **11.230674 RGB8 MAE [TARGET]**. The temporal comparison uses the difference between adjacent signed RGB8 residuals. The A5B **8 × 6 [CITED]** tile rules flag unexpected black tiles and clusters of isolated bright impulses. Each OIDN arm also checks its filtered float PFM for nonfinite values. The A2 operand has integer RGB8 at the screen boundary. The **256-sample [MEASURED]** render is the operational reference for this shot. [A5B screen](../a5b/RESULT.md) · [Screen code](screen.py)

Envelope SHA-256 `f4437c81d503b10208be16805219c344465e3347e86987ed77852b0aa73ab4f0` was sealed before read-only preregistration SHA-256 `95e148dcaa613eef8fb35a90c6c8532a6ecddfbabf49899db9bdd8a43a7ef701`, then comparison-start SHA-256 `89bd11aed494540b4185849fde0dfaf5f16fec9563099ec33a5712b99457714b` [MEASURED]. [Comparison start](runs/comparison-start.json)

A5C reached `ACCEPT` at `052aa5aeeb` with H1 reference grain `CONFIRMED`. In its event PNG comparison, minimum SSIM against raw **256 samples [MEASURED]** was **0.92247 / 0.92748 / 0.93120 [MEASURED]** for guided OIDN at **4 / 8 / 16 samples [MEASURED]**, and **0.73466 [MEASURED]** for raw A2. A5C measured event albedo up to **48.85 [MEASURED]** at **48 samples [MEASURED]**, above OIDN's documented **[0,1] [CITED]** range. Clamping only the guide yielded identical RGB8 output in every tested arm. The out-of-range values had no measured effect in that ablation. A5D reuses the original guided captures. [A5C result](../a5c/RESULT.md) · [High-sample metrics](../a5c/runs/metrics-all/receipt.json) · [Clamp metrics](../a5c/runs/metrics-range/receipt.json)

## Full-clip gross-defect results

The encoded screen reopened **38 frames and 37 consecutive transitions per arm [MEASURED]**. It used the repaired A5B display/encode on each retained warm OIDN capture and the pinned cold A2 production clip. The receipt contains every source-frame row and the native render, filter, display and cost bindings. Screen SHA-256 `f1766b9a0c4b04586f9d55de0cf3b70c8c7dc20cef597704d4ea4265574acbf4` [MEASURED]. [Screen receipt](runs/screen.json)

| Candidate | Minimum / mean SSIM [MEASURED] | Peak RGB8 MAE [MEASURED] | Peak temporal RGB8 MAE [MEASURED] | Nonfinite PFM / black / firefly frames [MEASURED] | Screen |
|---|---:|---:|---:|---|---|
| 4 samples + guided CUDA OIDN | 0.956728 / 0.970238 | 2.643025 | 3.250282 | 0 / 0 / 0 | PASS |
| 8 samples + guided CUDA OIDN | 0.959802 / 0.972379 | 2.393882 | 2.969374 | 0 / 0 / 0 | PASS |
| 16 samples + guided CUDA OIDN | 0.961898 / 0.973959 | 2.183690 | 2.745891 | 0 / 0 / 0 | PASS |
| A2 48 samples, denoise off | 0.841826 / 0.889945 | 5.115557 | 5.877836 | No PFM / 0 / 0 | SSIM below floor at 255–263 [MEASURED] |

The A2 miss is confined to the same event interval where A5C confirmed reference grain. The screen selects eligible OIDN operands for the blind under R6b. REA and the operator retain the visibility and preference decisions under R6c.

## Costs

Wall seconds per decoded footage second. A5 supplies complete pass-render, guided CUDA OIDN and legacy display/encode timings. The repaired A5B display and encode times are measured separately. Repaired end-to-end cold and warm timings are **AUSENTE — no inventar**. [A5 timing diagnostic](../a5/runs/reaction/timing-diagnostic.json) · [A5B repaired timings](../a5b/RESULT.md)

| Profile | Cold [MEASURED] | Warm [MEASURED] | Timing receipts |
|---|---:|---:|---|
| A2 Cycles CUDA 48 samples, denoise off | 206.82 | 101.99 | [Cold](../runs/reaction/prod-gpu/cold/receipt.json) · [Warm](../runs/reaction/prod-gpu/warm/receipt.json) |
| Cycles CUDA 4 samples + guided CUDA OIDN | 138.20 | 41.21 | [Cold](../a5/runs/reaction/cuda-4/cold/receipt.json) · [Warm](../a5/runs/reaction/cuda-4/warm/receipt.json) · [Repaired media](../a5b/runs/ocio-repair/arm-4/receipt.json) |
| Cycles CUDA 8 samples + guided CUDA OIDN | 139.22 | 44.42 | [Cold](../a5/runs/reaction/cuda-8/cold/receipt.json) · [Warm](../a5/runs/reaction/cuda-8/warm/receipt.json) · [Repaired media](../a5b/runs/ocio-repair/arm-8/receipt.json) |
| Cycles CUDA 16 samples + guided CUDA OIDN | 143.69 | 58.80 | [Cold](../a5/runs/reaction/cuda-16/cold/receipt.json) · [Warm](../a5/runs/reaction/cuda-16/warm/receipt.json) · [Repaired media](../a5b/runs/ocio-repair/arm-16/receipt.json) |

The repaired A5B receipts give display/encode wall seconds of **9.252/2.256**, **8.795/2.310** and **9.964/2.113 [MEASURED]** for the **4**, **8** and **16-sample** arms respectively. The A5B results table attaches those phase times to different arms. The receipt-bound values govern this report. [Per-arm source bindings](runs/screen.json)

Keep the **48-sample A2 Cycles CUDA [CITED]** production incumbent pending the visual decision, with the Reaction event flagged for review. Use **4-sample guided CUDA OIDN [MEASURED]** for preview and as the production challenger. It had the lowest recorded cold and warm cost among the passing OIDN arms.

## Blind and REA

The one pair lives at `ab/a5d/blind/pair-1/A.mp4` and `ab/a5d/blind/pair-1/B.mp4`. Its sealed, randomized mapping is in `ab/a5d/runs/private/pair-key.json`, mode **0600 [MEASURED]**. The common **240-frame [MEASURED]** black/silent leader preserves source ordinals. The staged excerpts reproduced the source decoded RGB and audio hashes. Both clips stayed undisplayed. [Approved neutral question](questions.json)

REA quick at `faacc4959d83f88d1e58c45f1ac8501ed88b2312` returned **rc 3 [MEASURED]**, `incomplete`, `visible_difference: unknown` with reason `full_required`. The bound request used source frames **241–278**, crop **0,0,1920,1080**, speed **1/1** and audio on [MEASURED]. The raw receipt echoes `ba68163060a75f8bf3610694f2ab196535425761103e345f9a1da96cc92d717f` and `9de4eafc80f17e9c496e3c6a470bc44c7b6965abcb58df0f58b378c97a521c45` in neutral file order. Its SHA-256 is `8c0ad9bdac318b0b2d797ce5ea43d8c53767725fe9a02118fb3bdcaa2db935dd` [MEASURED]. [REA handoff](~/Documentos/construct-rescate/build/rea/out/fb3d-cli-smoke-1205/HANDOFF_3D_CLI.md) · [Raw REA receipt](runs/rea/pair-1.receipt.json) · [Receipt binding](runs/blind-receipt.json)

## Verification

The scoped checks completed within **32 minutes [MEASURED]** of the first reference launch. The positive check reopens the captures, replay chronology, CUDA logs, all candidate comparisons, the neutral pair, and REA's echoed media hashes.

| Invocation | Exit [MEASURED] | Result |
|---|---:|---|
| `./check.sh positive` | 0 | `PASS_A5D_SCREEN_AND_BOUND_REA_QUICK` |
| `./check.sh envelope-n1` | 1 | `HOLD_FLOOR` |
| `./check.sh prereg-after` | 1 | `HOLD_PREREG` |
| `./check.sh cpu-denoise` | 1 | `HOLD_DEVICE` |
| `./check.sh label-leak` | 1 | `HOLD_LABEL_EXPOSED` |
| `./check.sh invalid` | 2 | Usage |

## Run and evidence

Run `./scoped.sh reference`, then `./scoped.sh qualify run` from `ab/a5d/`. The `/runs/` line in `ab/a5d/.gitignore` excludes capture data, receipts and the private pair key from Git. [Ignore rule](.gitignore) · [Qualification](qualify.py) · [Check](check.sh)
