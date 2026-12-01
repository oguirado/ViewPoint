# SN-D-HERO-R7 · Rigid template hero take

**`PASS_TEMPLATE_HERO` · pipeline `PASS_LIVE_RENDER` · production `WITHHELD`.** The fresh take uses the rigid `template` rig with keyed motion. The articulated joint-prototype repair ended at **6/20 oracle poses [MEASURED]** against **18/20 [TARGET]**, with verdict `REJECT` (`candidate_partial`). It remains a separate improvement line. [Joint result](../joint-prototype/RESULT.md) · [Independent comparison](../joint-prototype/evidence/oracle-repair/round6-assembly/compare.json)

| Verification | Result |
|---|---|
| Movie and sheet | **1920 × 1080, 24 fps, 288 frames, 12.000 s [MEASURED]**. Decoded to EOF. The gate regenerated all **12 contact frames [MEASURED]** and reproduced the sheet digest. [Movie](take.mp4) · [Sheet](contact-sheet.png) · [Contact receipt](evidence/round7/locked-01/contact-sheet.json) |
| Fresh render | `run-9ozoigk7` replayed admitted LOOK offline and rendered a fresh Eevee attempt through `run_morning.sh --rig-mode template`. Projected RAM headroom **36.60 GiB [MEASURED]** against **20 GiB [TARGET]**. Runner elapsed **247 s [MEASURED]**. The final scene reopened with **9 actor materials [MEASURED]** using `OPAQUE` for blend and shadow. [Pipeline receipt](evidence/round7/locked-01/pipeline-run.json) · [Render receipt](../../GEM-PIPELINE-PREP/LIVE/run-9ozoigk7/render/attempt-1ccspar_/receipt.json) · [Opacity](evidence/round7/locked-01/actor-materials.json) |
| Gate | Positive **rc 0**, changed-movie contrast **rc 1** with `movie_sha256_mismatch`, invalid arguments **rc 2 [MEASURED]**. [Positive](evidence/round7/locked-01/check-positive.json) · [Negative](evidence/round7/locked-01/check-negative.json) · [Invalid](evidence/round7/locked-01/check-invalid.json) |

Software rendering was stopped when its first frames projected beyond the runner's **7,200 s limit [CITED]**. The successful attempt used Eevee through the pipeline's lane locks. Qualified articulated replay and independent viewing and stance receipts are **AUSENTE**. Historical stubs are `ARTICULATED_ADAPTER.json` and `panel/CONTRACT.json`. [Manifest](MANIFEST.json) · [Harness usage](USAGE.md)

The Product Studio Wave C row, `MORNING_1128.md` and the Round 7 fallback brief scope this result. [Strategy](../ctx-1127c/STRATEGY_PRODUCT_STUDIO.md#L79) · [Morning packet](../../../../../w_autopilot/MORNING_1128.md)
