# SN-VIEW-U2 — view calibration: one view interface for eye POV, hero camera and any third-person angle

Read first (binding): /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/ASTRA_VIEW_STRATEGY_1130.md (unit U2) and /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/CTX_math.md, CTX_games_neuroludus.md. Consume /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u1 (Carbon ACCEPT: rig + gaze contract, scene adapter, per-frame facts; read ADAPTER.md first). Operator: maximum quality; his blind eye judges.

## Do
- Extend view-u1's headless scene adapter into a view module: every camera (the 5 shot cameras, an eye-POV camera bound to GemDroid's ocular axes with an authored eye-from-camera calibration, and free third-person/oblique cameras) exposes the same interface: world-from-camera, view matrix, projection matrix (with lens shift, sensor fit, crop), forward projection of a world point to delivery pixels with depth test, and inverse ray from a pixel. Unsupported optics return unresolved.
- Calibrate it against real Blender renders with scene fiducials: project independent fiducials and compare with their rendered pixel positions; unproject to rays and check they pass through the fiducials. Exercise free pose, lens shift, crop, eye-only rotation and direct seek to an arbitrary frame.
- Visible deliverable for the operator: a 3-view study clip of the Notice -> Approach glance (frames about 140-200): left the hero shot camera, middle GemDroid's eye POV (what the robot sees, with the PLAY cap where the gaze witness predicts, a small reticle at the predicted gaze point), right an oblique third-person view of the same moment showing the same head and hand positions. Same frames, synchronised.

## Deliverables (write surface: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u2 only)
- view-u2/VIEWS_study.mp4 (1080p24 triptych, labelled), view-u2/view.py (the module) and VIEW.md (API, frames, units, validity domains), calibration evidence, RESULT.md with measured reprojection errors.
- check.sh positive (rc 0): fiducial reprojection error below a stated px across all cameras and the tested lens shifts/crops; ray-fiducial distance below a stated mm; the eye-POV reticle (predicted gaze point) lies on the PLAY cap in the rendered POV frames during the hold 174-193; seek to arbitrary frames reproduces sequential evaluation. Negative (rc 1): eye camera attached to the head instead of the eye; reuse of the preceding frame's pose; wrong film gate/sensor fit. Each must name the offending mount, time or projection.

## Constraints
- Feature freeze: no installs or models, 0 paid calls. Blender -b only, never display :0.
- Every Blender run inside systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0, nice 15, MemAvailable >= 20 GiB before launch. Keep the study clip render modest (it can use fewer samples; it is a study, not the hero take).
- Kill only exact PIDs you started. Never commit. Other lanes read-only.
