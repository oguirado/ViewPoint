# SN-VIEW-U2 · View calibration

**PASS_TECHNICAL.** The labeled `VIEWS_study.mp4` shows the hero shot, GemDroid’s right-eye POV, and an oblique view of the same performance. The clip decodes at 1920 × 1080 and 24 fps across 61 source frames, 140–200 [MEASURED]. The audio excerpt aligns with U1 at 0.999957 waveform correlation [MEASURED]. [Study clip](VIEWS_study.mp4)

| Gate | Result |
|---|---|
| Rendered calibration | 60 fiducials in 10 configurations [MEASURED], covering all five shot cameras, eye POV, oblique, a rolled free pose, and shifted and cropped film gates. Maximum error was 0.12523 px and 0.9128 mm [MEASURED], below 0.35 px and 1.5 mm [TARGET]. |
| Eye mount and seek | An eye-only turn changed the optical axis by 10.886° with zero head-matrix change [MEASURED]. All 12 nonsequential seeks [MEASURED] exactly matched sequential evaluation. The study snapshots also matched the replay across all 61 frames [MEASURED]. |
| PLAY hold | The reticle was on the rendered PLAY cap in all 20 hold frames, 174–193 [MEASURED], at least 23.92 render px from the matte edge [MEASURED]. The predicted reticle was within 0.000562 px of the projected PLAY target [MEASURED]. |
| Negative controls | The gate rejected the `bone_5` mount, frame 159 pose used at frame 160, and `HORIZONTAL` substituted for `VERTICAL` in `fixture-08`. The wrong gate produced 80.02 px maximum reprojection error [MEASURED]. |

The positive gate returned 0, the negative gate returned 1 after all intended rejections, and an invalid invocation returned 2 [MEASURED]. [Positive receipt](evidence/check-positive.json) · [Negative receipt](evidence/check-negative.json) · [Invalid invocation](evidence/check-invalid.json)

The study uses the right ocular joint, an authored 7 mm [TARGET] optical offset, a fixed oblique camera and a fixed hero crop. The alternate panels used CPU Eevee at 4 samples [MEASURED]. Their scoped render took 172.46 s with 34.54 GiB projected admission headroom [MEASURED]. [Scope receipt](evidence/study-scope.json) · [API and conventions](VIEW.md)

Contract stubs, an independent U2 Carbon verdict, formal vision-pool receipt and operator blind preference are **AUSENTE**. [Input pins](evidence/input-pins.json) · [Manifest](MANIFEST.json)

The supplied SN-VIEW-U2 corpus scopes this report.
