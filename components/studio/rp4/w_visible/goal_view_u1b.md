# SN-VIEW-U1B — face-axis contract: the visor and eyes sit centred on GemDroid's face, aligned with the body's front

Operator review of view-u1 (30 Nov, his words): "el enfoque de los ojos es erróneo, siguen están en la capa de los brazos ... seguía sin realmente estar los ojos alineados con el centro de la cara". He liked that GemDroid looks at where it presses PLAY (keep that). Look at /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u1/before-after-approach.png frame 181: the visor sits on the side of the dome, above the arm, not on the front of the face.

Read first: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u1 (ADAPTER.md, rig_contract.py, scene_adapter.py, facts/, RESULT.md), /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/ASTRA_VIEW_STRATEGY_1130.md, /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/CTX_games_neuroludus.md.

## Do
- Define the character's canonical frame from the rig at rest: body forward axis (the direction the body faces and walks; the arms sit on the left/right of the sagittal plane), up axis, sagittal plane. Record it in the facts.
- Re-seat the visor and both eyes on the front of the head: visor centre on the head's forward axis at neutral pose, eyes symmetric about the sagittal plane, at a stated height on the dome. The arms must stay at the sides, well away from the visor in every shot.
- Keep view-u1's gaze cascade (eyes 145 -> head 150 -> torso 156, aim to PLAY), now with the face truly centred, so that the head turn needed to look at PLAY is the real head yaw, not a misplaced visor. Re-check joint limits after re-seating.
- Keep cameras, cuts, contact 215, ignition 219, reaction, and the locked audio from sound/take.mp4.

## Deliverables (write surface: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u1b only)
- take.mp4 (1080p24, 288 frames, audio stream copied), contact-sheet.png, before/after frames (view-u1 vs view-u1b) at 29, 127, 145, 181 and two Reaction frames, facts per frame, RESULT.md with measured values.
- REVIEW_blind.mp4: view-u1 vs view-u1b, X/Y random, same audio; key only in KEY_operator.json.
- check.sh positive (rc 0): at rest, angle between the visor centre direction and the body forward axis < 3 deg; eye centres mirror about the sagittal plane within a stated mm; minimum 3D distance between the visor and each arm across all frames above a stated mm; with head yaw = 0 the face projects to the screen-space centre of the head silhouette in a front calibration render within a stated px; gaze aim and cascade checks from view-u1 still pass; cryptomatte provenance still pass. Negative (rc 1): view-u1's scene (visor off-axis); a visor rotated 30 deg toward an arm; asymmetric eyes.

## Constraints
- Feature freeze, 0 paid calls, Blender -b only, never display :0. Every Blender run in systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0, nice 15, MemAvailable >= 20 GiB. Another unit (SN-VIEW-U2) may be rendering: run one Blender job at a time yourself and respect admission.
- Kill only exact PIDs you started. Never commit. Other lanes read-only.
