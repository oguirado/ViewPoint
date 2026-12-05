# A5C · OIDN_FRAMES_255_263_DIAGNOSIS

**Reference grain explains the A5B screen failure.** On source frames **255–263 [MEASURED]**, all retained CUDA OIDN arms agree substantially more closely with a cold **256-sample [MEASURED]** Cycles CUDA reference than the undenoised A2 **48-sample [CITED]** reference does. Applying the same OIDN filter to the retained **48-sample [MEASURED]** beauty reproduces the discrepancy against its own native save. The excess concentrates on the right-side set around PLAY, the stand and the CRT. [A5B `HOLD_SCREEN` at commit `2fb69dcb73`](../a5b/RESULT.md) · [A5 `HOLD_COLOR`](../a5/RESULT.md) · [A2 shot](../shot.json) · [Cold reference](runs/high/cold/receipt.json) · [High-sample comparisons](runs/metrics-all/receipt.json)

The study ran in **686 s [MEASURED]** from the sealed start through the final metric receipt. On-disk preregistration SHA-256 `24cdc2a64fa1481a2f77d05a9f7f5d64f60cc3b9110bfe33537bc77bc5cb9846` precedes the first experiment. The `/runs/` line in `.gitignore` keeps receipts and non-blind diagnostic PNGs out of Git. [Preregistration](prereg.json) · [Start](runs/start.json) · [Ignore rule](.gitignore)

## Measurements

Each cell gives **minimum SSIM / maximum RGB8 MAE / maximum temporal RGB8 MAE [MEASURED]** on display PNGs. Temporal differences use transitions wholly inside the window. Coordinates are top-left-origin delivery pixels and identify the highest-error spatial tile at peak full-frame MAE. The cold **256-sample** reference covers the event only, as preregistered. [Retained and decoded metrics](runs/metrics-base/receipt.json) · [Ablation metrics](runs/metrics-ablation/receipt.json) · [High-sample metrics](runs/metrics-all/receipt.json)

| Reference and candidate | Clean 245–253 [MEASURED] | Event 255–263 [MEASURED] | Peak tile, clean / event [MEASURED] |
|---|---:|---:|---|
| A2 raw vs retained 16 + OIDN | 0.78757 / 4.054 / 4.534 | 0.69804 / 5.361 / 4.923 | (1440,900) / (1440,900) |
| Same capture, raw 48 vs 48 + OIDN | 0.79358 / 3.902 / 4.338 | 0.70502 / 5.203 / 4.719 | (1440,900) / (1440,900) |
| A2 raw vs 16 + beauty-only OIDN | 0.78799 / 4.052 / 4.529 | 0.69867 / 5.350 / 4.912 | (1440,900) / (1440,900) |
| A2 raw vs 16 + OIDN with prefiltered guides | 0.78769 / 4.053 / 4.522 | 0.69877 / 5.345 / 4.898 | (1440,900) / (1440,900) |
| Raw 256 vs A2 raw 48 | — | 0.73466 / 5.051 / 4.607 | — / (1440,900) |
| Raw 256 vs 4 / 8 / 16 + guided OIDN | — | 0.92247 / 2.496 / 2.892 · 0.92748 / 2.212 / 2.619 · 0.93120 / 2.006 / 2.423 | — / (1680,900) |
| Raw 256 vs 48 + guided OIDN | — | 0.93534 / 1.808 / 2.204 | — / (1680,900) |
| Same capture, raw 256 vs 256 + guided OIDN | — | 0.94161 / 1.584 / 1.908 | — / (1440,900) |

The tiles above are **240 × 180 px [MEASURED]**. Per-frame receipts carry the top spatial and temporal tiles separately. At frame **262 [MEASURED]**, the hot tile’s local detail residual against a **3 px [MEASURED]** Gaussian blur fell from **15.336 to 6.413 RGB8 MAE [MEASURED]** when raw samples increased from **48 to 256 [MEASURED]**. The A5B encoded **16-sample** arm has event SSIM **0.82497 [MEASURED]** and full-clip peak temporal MAE **6.1110 [MEASURED]**, on the exit transition into frame **264 [MEASURED]**. [Event crop, raw 256 vs A2](runs/metrics-all/crops/event_s256-native_vs_a2_262.png) · [Clean crop, raw 48 vs guided 48](runs/metrics-ablation/crops/clean_s48-native_vs_s48-guided_253.png) · [A5B repaired screen](../a5b/runs/ocio-repair/screen.json)

## Hypotheses

| Hypothesis | Verdict | Discriminating evidence |
|---|---|---|
| **H1 reference grain** | **CONFIRMED** | The same-capture **48-sample** filter reproduces the event excess. Against cold raw **256**, the **4/8/16/48-sample** OIDN arms improve spatial, temporal and SSIM measurements over raw **48**. High-sample reference grain remains detectable. [Cold CUDA](runs/high/cold/receipt.json) · [Filter outputs](runs/filter-retained/receipt.json) |
| **H2 auxiliary mismatch** | **REFUTED** | EXR/PFM samples match exactly at native orientation. Flipping or displacing the guide worsens same-pass registration. Normal components remain in the documented signed range. The **48-sample** albedo reaches **48.85 [MEASURED]** in the event, above the documented **[0,1] [CITED]** range. Clamping only albedo produces identical RGB8 output in every tested arm. Removing guides and prefiltering them with CUDA before `--clean_aux` leave the excess. [EXR/PFM audit](runs/passes-retained/receipt.json) · [Cold pass audit](runs/passes-high/receipt.json) · [Clamp metrics](runs/metrics-range/receipt.json) · [OIDN RT input specification](~/.local/opt/oidn-build/install/share/doc/OpenImageDenoise/README.md:1714) |
| **H3 scene event** | **INCONCLUSIVE** | `CINE E · Reaction` stays active. Its swing brings more CRT and stand into frame as the practical and spill rise. The antennae project well above and left of the dominant tiles. The scene audit found no motion blur, camera cut, active particles or volume in the interval. Disabling depth of field, holding both CRT lights, and holding camera transform at the clean pose each leave event spatial excess. The camera hold reduces temporal residual in both windows. [Evaluated scene](runs/scene/receipt.json) · [DOF and light controls](runs/metrics-scene/receipt.json) · [Camera control](runs/metrics-camera/receipt.json) |
| **H4 coherent detail suppression before encode** | **INCONCLUSIVE** | Native and repaired-bypass RGB8 agree exactly in both windows. The denoised discrepancy is already present in PNGs. At **256 samples [MEASURED]**, guided and beauty-only OIDN retain smaller residuals in the same part of frame. An independent convergence comparison would distinguish residual Monte Carlo grain from coherent signal loss. [Bypass and A5B encoded contrast](runs/metrics-base/receipt.json) · [High-sample ablation](runs/filter-high/receipt.json) · [Event crop at 256 samples](runs/metrics-all/crops/event_s256-native_vs_s256-guided_263.png) |

The H3 subset used clean **249–251** and event **258–260 [MEASURED]**. The baseline event triplet was **0.70815 / 5.205 / 2.824 [MEASURED]**. Holding the CRT lamps gave **0.71942 / 5.015 / 2.710**, disabling depth of field gave **0.71327 / 5.104 / 2.755**, and holding the camera transform gave **0.73683 / 4.682 / 1.501 [MEASURED]**. The top spatial tile stayed at **(1440,900) [MEASURED]**. The camera hold gave clean **0.83256 / 3.277 / 1.375 [MEASURED]**. [Paired controls and crop roster](runs/metrics-scene/receipt.json) · [Held-camera comparisons and crops](runs/metrics-camera/receipt.json) · [Hash-pinned verdicts](runs/verdicts.json)

## Production decision

Keep the A2 **48-sample [CITED] undenoised Cycles CUDA** production profile. The next unit should qualify a converged, higher-sample reference and seal an A/A envelope from **at least three independent cold captures [CITED, R6a]** on the same display and encode path. Run the fixed candidate screen against that reference. Keep albedo in the documented range if the guided path is carried forward. The current A5B thresholds and `HOLD_SCREEN` stay in force. REA and operator preference for OIDN are **AUSENTE — no inventar**. [Sealed A5B A/A envelope](../a5b/runs/envelope.json) · [Frozen A5B screen](../a5b/prereg.json)

## Verification

The authority reopens the preregistration clock and hash, the sealed three-capture envelope, Cycles CUDA device readbacks, OIDN GB10/CUDA readbacks, and both windows of receipt-pinned metrics for every verdict. [Check](check.sh) · [Verifier](verify.py)

The Carbon F1 rerun used the runner's `negative <case>` form and the direct `<case>` form. Each control first validates its original evidence and then submits a temporary fixture to the same gate. The fixtures move the sealed preregistration copy past the experiment start, supply an OIDN CPU readback for a CUDA request, and clear the first H1 event metric digest. [Preregistration clock](runs/start.json) · [Verdict bindings](runs/verdicts.json)

| Invocation | Exit [MEASURED] | Output |
|---|---:|---|
| `check.sh positive` | 0 | `PASS_A5C_DIAGNOSIS` |
| `check.sh negative prereg-after` and direct form | 1 | `HOLD_PREREG` |
| `check.sh negative cpu-denoise` and direct form | 1 | `HOLD_DEVICE` |
| `check.sh negative verdict-unpinned` and direct form | 1 | `HOLD_EVIDENCE` |
| `check.sh invalid` and `check.sh negative positive` | 2 | Usage |

Carbon F2 (`INFO`) belongs to the `pilot_unit.sh` maintainer for the next review-pack regeneration. That work covers the unit-file contents and digests, DeepSeek runner custody and the repository-specific strategy bindings.
