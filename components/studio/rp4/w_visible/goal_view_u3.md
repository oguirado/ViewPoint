# SN-VIEW-U3 — audience readability: restage the cameras so GemDroid's centred face reads

Read first (binding): /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/ASTRA_VIEW_STRATEGY_1130.md (unit U3), /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u2/VIEW.md and view.py (the calibrated view interface: use it for every camera decision), /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u1b (RESULT.md, rest-frame.json, facts/, OPERATOR_NOTE_1130.md). Operator: maximum quality; his eye judges; the first-person camera impressed him.

## Why
view-u1b fixed the anatomy: the visor and eyes are now centred on the face and aligned with the body's forward axis (view-u1 had the face 72 degrees off axis, facing the camera over the arm). But the existing shots film GemDroid in profile while it walks to the TV, so the centred face is now barely visible. Fix the staging, not the face.

## Do
- Using the U2 view interface (projection, visibility, depth), re-solve the cameras of Notice and Approach (and adjust Contact or Reaction only if needed) so that the audience reads GemDroid's face: three-quarter front views, both eyes visible, the nearer eye readable through the push-in until an authored focus transfer to PLAY. Keep the 180-degree rule relative to the action axis (GemDroid -> TV), the cut frames 55/203/222/240, the performance (from view-u1b), contact 215, ignition 219 and the locked audio.
- In Notice, the head turn toward the dark screen must read on camera.
- Camera moves stay gentle and motivated (dolly/push-in), lens choices stated per shot.
- Regenerate the U2 three-view study (hero | right-eye POV | oblique) on the view-u1b performance and the new cameras.

## Deliverables (write surface: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u3 only)
- take.mp4 (1080p24, 288 frames, audio copied), contact-sheet.png, SHOTS.json (camera, lens, move, solved constraints per shot), before/after frames (view-u1b vs view-u3), VIEWS_study.mp4, RESULT.md.
- REVIEW_blind.mp4: view-u1b vs view-u3, X/Y random, same audio; key in KEY_operator.json only.
- check.sh positive (rc 0), all computed with the U2 view module and verified on renders: visible eye-patch area of each eye above a stated px on at least a stated share of Notice/Approach frames; face (visor) inside the frame with headroom and lead room within stated bounds; no prop occluding the nearer eye edge until the focus transfer; near-plane clearance; focus on the named surface (blur calibrated against a render); action-axis side consistent across cuts; worst-exposure frame reported. Negative (rc 1): the view-u1b profile cameras (face unreadable); an eye-edge occlusion with the centre clear; focus left on the background; a camera crossing the axis.

## Constraints
- Feature freeze, 0 paid calls, Blender -b only, never display :0. Every Blender run in systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0, nice 15, MemAvailable >= 20 GiB. CPU Eevee as before.
- Kill only exact PIDs you started. Never commit. Other lanes read-only.
