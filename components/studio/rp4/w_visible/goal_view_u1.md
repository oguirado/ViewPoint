# SN-VIEW-U1 — rig and gaze contract: the eyes acquire PLAY, the head follows, the torso carries the turn

Read first (binding): /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/ASTRA_VIEW_STRATEGY_1130.md (Astra 6.2 strategy; this is its unit U1) and the curated context /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/CTX_*.md (NeuroLudus animation/cinematics, Papers_Software, OmniCodex patterns, math-router). Operator direction: maximum quality, no hurry; his blind preference judges.

Defect to fix: in /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/face (SN-V-FACE) the Notice and Approach shots composited the edited head as a 2D plate over cine2, and Contact/Ignition reused cine2 pictures, so the face and eyes act out of time with the body. Inputs: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/face (take.blend, SHOTS.json, RESULT.md, evidence/), /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/cine2, /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/sound (audio is locked: reuse sound/take.mp4's audio stream unchanged).

## Do
- Rig contract: every visible part of GemDroid (head, visor, eyes, antennas) is bound to evaluated bones of one rig; no character image plates, no bone-tracked cards. Rebuild Notice and Approach (and any shot that reused cine2 pictures with the old head) as true renders of the rigged character.
- Gaze contract: at an authored cue the eyes acquire the PLAY cap (computed look-at from evaluated eye positions to the cap, within joint limits), the head follows a few frames later, the torso carries the turn (classic eyes -> head -> torso cascade). Keep cameras, cuts (55/203/222/240), contact 215, ignition 219 and the reaction performance.
- A minimal headless scene adapter (Blender -b) that exports per-frame facts: bone transforms, eye positions and ocular axes, cap position, and per-eye aim error. This is the seed of the view engine; keep it small and documented.

## Deliverables (write surface: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u1 only)
- view-u1/take.mp4 (1080p24, 288 frames, same cuts, audio stream copied from sound/take.mp4), contact-sheet.png, before/after Notice and Approach frames (face vs view-u1), facts export (JSON per frame), RESULT.md with measured values.
- view-u1/REVIEW_blind.mp4: face/take.mp4 vs view-u1/take.mp4, X/Y random, same audio on both; key only in view-u1/KEY_operator.json.
- check.sh positive (rc 0): provenance trace: every visible head/visor/eye pixel region in the final frames comes from evaluated character geometry (for example an object-index or cryptomatte pass), with no image plate in the compositor; perturb root, head and eye bones independently and confirm the predicted landmark motion in a re-evaluation; per-eye aim error to PLAY below a stated angle during the hold; cascade order eyes before head before torso with stated frame lags; joint limits respected; decode checks.
- check.sh negative (rc 1): replay face's head plate; a bone-tracked image card; an eye bound to the wrong driver; a gaze cue shifted while preserving its endpoint. Each must fail on a distinct named check (provenance, binding, timing).

## Constraints
- Feature freeze: no installs or models, 0 paid calls. Blender -b only, never display :0.
- Every Blender run inside systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0, nice 15, MemAvailable >= 20 GiB before launch; render settings as in face (CPU Eevee 24 samples) within about 90 min unless the NVIDIA GPU is reachable.
- Kill only exact PIDs you started. Never commit. Other lanes are read-only.
