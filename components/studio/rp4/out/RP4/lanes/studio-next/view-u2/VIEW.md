# SN-VIEW-U2 · View calibration

Use `view.py` from Blender's Python runtime. The module extends the evaluated `SN-VIEW-U1` scene adapter and reads `view-u1/take.blend` through the caller's active scene. `snapshots.jsonl` exports the common evaluated rig and all view records for source frames 1–288 [MEASURED]. The five shot views are `CINE A · Notice`, `CINE B · Approach`, `CINE C · Contact`, `CINE D · Ignition` and `CINE E · Reaction`. The study adds `U2 | Right eye POV` and `U2 | Oblique`.

## API

| Entry point | Contract |
|---|---|
| `capture(scene, frame, cameras, eye=None, oblique=None, hero_raster=None, study_raster=None)` | Evaluates the active Blender scene at an absolute integer frame through U1. Returns the snapshot record and a mapping from camera names to `View` or `Unresolved`. Shot cameras may be inactive at the requested frame. Pass separate raster declarations when rendering the study against a different film. |
| `View.from_object(camera, graph, raster)` | Reads the evaluated pose and intrinsics of any Blender perspective camera. This also covers third-person rail and constrained cameras. |
| `View.build(name, world_from_camera, optics, raster)` | Builds the same interface from explicit matrices and optics. `look_pose(position, aim)` constructs a free camera aimed from a world position. Callers can also supply their own rigid pose with arbitrary roll. |
| `eye_pose(scene, graph, side="Right", eye_from_camera=EYE_FROM_CAMERA)` | Composes the rigid evaluated ocular transform with the authored mount. The supplied study uses `VIEW | Right ocular` on `Armature`. The left joint is available through `side="Left"`. |
| `view.project(world_point, surface_depth_m=None, depth_bias_m=...)` | Returns `Projection(pixel, depth_m, status)`. Status is `behind`, `clipped_depth`, `outside_crop`, `occluded`, or `in_frame`. The optional sample must be positive axial depth from the same camera, raster and instant. |
| `view.ray(pixel)` | Returns world-space optical origin and unit direction, or `Unresolved` for a pixel outside delivery. Clip the resulting ray by axial near and far depth when querying scene geometry. |
| `view.to_record()` | Serializes optical pose, view and projection matrices, full film, crop, pixel aspect, film gate and depth limits. `Unresolved` carries a `status` and a `reason`. |

```python
import bpy
from view import EYE_CAMERA, EYE_LENS_MM, EYE_NEAR_M, Raster, View, capture, study_camera

scene = bpy.context.scene
shots = [marker.camera for marker in scene.timeline_markers if marker.camera]
eye = study_camera(scene, EYE_CAMERA, EYE_LENS_MM, EYE_NEAR_M)
row, cameras = capture(scene, 181, shots, eye=eye, study_raster=Raster(512, 484))
pov = cameras[EYE_CAMERA]
if isinstance(pov, View):
    play = pov.project(row["play_cap_position_m"])
    if play.status == "in_frame":
        ray = pov.ray(play.pixel)
```

## Coordinates and validity

- World points, camera translations and clip distances are in meters. Lens and sensor dimensions are in millimeters. Shift uses Blender's normalized film-gate units. Time is in seconds since source frame 1 [CITED from U1].
- Matrices are row-major on serialization and multiply column vectors. Camera local axes are right `+X`, up `+Y` and forward `-Z`. The view matrix is camera-from-world. The projection matrix maps to full-film homogeneous clip space. Delivery mapping then applies the top-left crop with half-open integer bounds. The top-left pixel center is `(0.5, 0.5)`. Pixel aspect is applied before the crop.
- The eye joint's forward axis is local `+Y`. The authored camera is aligned to that axis with its nodal point 7 mm [TARGET] forward of the joint origin. The rigid eye transform removes armature scale from the mount distance. The study reticle projects a point on the independently evaluated ocular axis. PLAY center comes from the U1 scene adapter. Cryptomatte covers `PLAY Button` and its `PLAY triangle` face marking.
- Perspective pinhole geometry covers shift, `AUTO`, `HORIZONTAL` and `VERTICAL` sensor fits, non-square pixels, near/far clipping and rectangular delivery crops. Orthographic, panoramic and nonlinear optics are unresolved. Samples describe the evaluated shutter instant. Bokeh, compositor warps, transparency and motion blur require separate visibility evidence. An `in_frame` point has passed the frustum and any supplied depth sample.
- The labeled study uses hero frames from U1's delivered beauty, cropped at `(330, 0, 1470, 1080)` [TARGET]. The eye and oblique panels use 512 × 484 [TARGET] CPU Eevee renders. All panels resize to 608 × 576 [TARGET] in the study. The matched audio excerpt starts at sample 278000 [MEASURED] of the locked U1 stream and is encoded as AAC in the study.

## Verification

`./check.sh positive` rerenders color-coded, constant-depth fiducials through Blender's camera and measures their image centroids. It unprojects those centroids using the module, tests the hold matte against the reticle, and compares direct seeks and decoded panels to their same-frame sources. `./check.sh negative` requires the eye-to-head attachment, previous-frame pose, and wrong film gate to fail at their named checks. Published fixtures and run receipts are under `evidence/calibration/` and `evidence/`. The check writes its own scratch receipt under `.runtime/checks/`.

To rebuild the clip from this lane, run the scoped render followed by the assembler.

```bash
python3 scope.py study ../view-u1/take.blend --python render_study.py
python3 assemble.py
```

## Input receipts

- `ctx.md` · SHA-256 `ba4300ff1c134b44a522bbb822f11c427573fa946a708867c07a2a875db12d58` [CITED].
- `wave/oneshot-inputs/task.md` · SHA-256 `c2ee3445f56c8f7af6fb894af29d50c6f41c5550bcb1f3fb41fb15f8be103c5b` [CITED].
- `/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/ASTRA_VIEW_STRATEGY_1130.md` · U2 strategy.
- `/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/CTX_math.md` · projection and independent calibration context.
- `/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/CTX_games_neuroludus.md` · evaluated ocular pose and absolute-time replay context.
- `/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u1` · `SN-VIEW-U1`, Carbon `ACCEPT` [CITED from task package], technical `PASS_TECHNICAL` [CITED from U1]. Used `ADAPTER.md`, `MANIFEST.json`, `RESULT.md`, `take.blend`, `take.mp4`, `scene_adapter.py`, `rig_contract.py`, `render_take.py`, `scope.py` and `evidence/render-frames.jsonl`. The latter binds each reused hero beauty frame to the scene and camera. [Input digests](evidence/input-pins.json)

The supplied SN-VIEW-U2 corpus scopes this interface and its calibration.
