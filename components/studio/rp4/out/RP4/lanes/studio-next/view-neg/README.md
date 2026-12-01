# SN-VIEW-NEG · REA Vision SDK fixtures

The fixture bundle contains `positive`, `visor_rotated_toward_arm` and `asymmetric_eye_centres`. Each case contains delivery samples `0001`, `0029`, `0127`, `0145`, `0181`, `0240` and `0259`, plus the orthographic sample `0000` [MEASURED]. The orthographic sample and the first delivery sample bind to the same evaluated pose. Each raster is 1920 × 1080 [MEASURED].

`retained-positive/receipt.json` pins the retained U1B delivery rasters, scene facts, coverage and paired U2 cameras.

| Relative path | Content |
|---|---|
| `frames/NNNN.png` | Blender beauty for `positive`. The adverse fixtures use the corresponding Blender render in the face region and the positive render outside it. |
| `raw-frames/NNNN.png` | Original Blender beauty for each adverse fixture. Its digest is recorded by `render.py` and checked against the sample’s render receipt. |
| `passes/NNNN.png`, `id-map.json` | Indexed PNG generated from the largest eligible per-object Cryptomatte coverage at each pixel. Palette indices identify the visor, right lens, left lens and dome. |
| `coverage/{role}-NNNN.png` | Named Blender object coverage for the visor, both eyes, dome and combined face region. |
| `facts/NNNN.json` | `rp4.sn-view-u1b.frame/v1` with evaluated bones, ocular positions and axes, lens and visor marks, PLAY target and neutral face-axis geometry. |
| `camera/NNNN.json` | Evaluated U2 `View` record with world-from-camera, intrinsics, sensor fit, view and projection matrices, pixel aspect and crop. The front sample supplies Blender’s orthographic projection matrix through the same `View` mapping. |
| `render-records/NNNN.json` | CPU renderer, scene parent, raw artifact digests, calibration residuals and mutation transform. |
| `source.json`, `occurrence.json` | Sample map, beauty provenance, defect and pose binding, projected landmark and mesh bounds, indexed-pass centroids and visibility. Each adverse source pins the positive input manifest used for its background. |
| `input-manifest.json` | Canonical `vp.vision.input_manifest/v1` that pins actual rendered and derived evidence by relative path and SHA-256. |

## Landmark validation

The gate reprojects each physical landmark through the serialized camera and verifies the ID raster against the named mattes. `bbox_px`, `centroid_px` and `residual_px` describe the whole visible object. `landmark_visibility` describes the projected physical point. Full coverage by a competing named object establishes occlusion. Mixed coverage or an unlabelled pixel leaves visibility indeterminate. `support_centroid_px` and `support_residual_px` use same-ID pixel centres within twice the configured acceptance radius, and are null when the landmark lacks direct ID support. The gate checks the local centroid against the existing footprint-derived limit and requires visible support for the visor and both eyes in the orthographic witness. The largest accepted local residual was 22.34 px [MEASURED].

At positive `0127` [MEASURED], the visor landmark falls on `FACE | Left eye` at 65535 [MEASURED] coverage. The visible visor spans 11252 pixels [MEASURED], with a whole-object residual of 55.84 px [MEASURED] and a configured cap of 40.00 px [MEASURED]. The serialized projection agrees with the exported projection to 0.0000314 px [MEASURED]. The gate records the occlusion and retains the whole-object residual.

The local eye mirror verdict uses the sagittal plane of the face assembly. `eye_mirror_head_plane_mm` records reflection about the rig plane for REA. The rotation fixture measures 427.21 mm [MEASURED] on the rig plane. The front silhouette measurement independently compares the dome’s x-centre with the projected visor landmark.

## Pixel validation

Assembly derives the region from the union of the clean and adverse face coverage, with a linear feather through fixed padding around the union’s bounding box. The gate reopens both original renders, replays the composite and measures maximum absolute stored channel difference over every pixel outside the padded region. It also checks for actual pixel contrast on the mutated objects wherever a clean or adverse matte gives them visible coverage. Both sealed adverse fixtures measured 0 [MEASURED] outside-region code difference. The original renders measured 120 [MEASURED] for `visor_rotated_toward_arm` and 4 [MEASURED] for `asymmetric_eye_centres`. The largest padded region covered 15.51% [MEASURED] of the raster.

## Replay

Run from this lane. The original scope receipt is `evidence/render-scope.json`. For any needed Blender render, use `python3 -B scope.py render ../view-u1b/take.blend --python render.py` with the required frame keys after `--`.

```bash
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
python3 -B assemble.py
./check.sh positive > evidence/check-positive.json
./check.sh negative > evidence/check-negative.json
python3 -B write_manifest.py
```

The positive gate returned `PASS` with rc 0 [MEASURED]. The negative gate returned `NEGATIVES_REJECTED` with rc 1 [MEASURED] after both intended rejections. An invalid fixture returns `HARNESS_ERROR`. [Result](RESULT.md) · [Manifest](MANIFEST.json)

The SN-VIEW-NEG goal and its pinned studio and REA input files scope this fixture schema.
