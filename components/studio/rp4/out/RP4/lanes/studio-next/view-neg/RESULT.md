# SN-VIEW-NEG · PASS

`python3 -B assemble.py` returned rc 0 [MEASURED]. `./check.sh positive` returned `PASS`, rc 0 [MEASURED]. `./check.sh negative` returned `NEGATIVES_REJECTED`, rc 1 [MEASURED], with `REJECT` for the wrong defect declaration (`occurrence.defect_binding`) and mismatched camera (`occurrence.camera_binding`). Both modes previously returned `HARNESS_ERROR`, rc 2 [MEASURED]. [Assembly](evidence/assemble.json) · [Positive](evidence/check-positive.json) · [Negative](evidence/check-negative.json) · [Previous failure](evidence/check-positive-before.json)

**Assumption and diagnosis.** The pinned render and camera refer to the same evaluated occurrence. At positive frame 127 [MEASURED], the serialized camera reprojects the visor mark within 0.0000314 px [MEASURED]. The mark lands on full left-eye coverage and has zero visor coverage. The centroid of the 11252 visible visor pixels sits 55.84 px away, above the 40.00 px limit [MEASURED]. This is a landmark visibility defect in the gate. The revised check measures a local ID centroid for visible marks and records the occluded mark with null local support. [Occurrence](positive/occurrence.json) · [Controls](evidence/fix-controls.json)

| Fixture | Neutral visor angle [MEASURED] | Face-plane eye mirror [MEASURED] | Front visor offset [MEASURED] | Peak local residual [MEASURED] | Peak outside-region code difference, fixture / raw [MEASURED] |
|---|---:|---:|---:|---:|---:|
| `positive` | 0.0000168° | 0.0000599 mm | 0.50 px | 22.34 px | Reference |
| `visor_rotated_toward_arm` | 30.00001° | 0.0001297 mm | 280.02 px | 5.47 px | 0 / 120 |
| `asymmetric_eye_centres` | 0.0000168° | 12.00005 mm | 0.50 px | 22.34 px | 0 / 4 |

The adverse fixture beauties were assembled from the pinned Blender renders. The largest compositing region covers 15.51% [MEASURED] of the raster. The raw images remain available under each adverse case’s `raw-frames/` and are sealed alongside the derived beauties. The original scoped CPU render admitted with 20.74 GiB projected headroom and completed with rc 0 in 741.696 s [MEASURED]. This repair reused that render. [Render receipt](evidence/render-scope.json) · [Schema](README.md) · [Manifest](MANIFEST.json)

The rotation fixture’s rig-plane mirror residual is 427.21 mm [MEASURED]. The local eye verdict uses the face assembly’s sagittal plane. Independent REA U07 qualification and U11 M1 receipts are **AUSENTE — no inventar**.

The supplied SN-VIEW-NEG goal and its pinned studio and REA files scope these results.
