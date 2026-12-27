# SN-V-CINE2 — fix the visible model defects and lift render quality of the SN-V-CINE short (visible-change wave V1)

Operator ruling 30 Nov: only big, visible improvements; his blind preference is the judge. SN-V-CINE (/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/cine, Carbon ACCEPT) gave a 5-shot full-look short. Its RESULT.md and contact sheet show three visible defects that this unit must fix. Do not change the cameras, cuts, timing or motion.

Read first: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/cine/ (RESULT.md, SHOTS.json, build_cine.py, render_cine.py, take.blend, contact-sheet.png), /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/incumbent/frozen/takes/run-i58fatf1/ (read only).

## Fix
1. Head-body gap. In close shots a dark open slot between the head dome and the body reads like an open mouth. Close it: the head must sit on the body with no visible gap from any of the 5 cameras (adjust the head placement or the collar geometry, or add a neck/collar ring; keep the head pivot working).
2. Close-up geometry. In the Contact shot (63 mm) the arm and hand show ragged, faceted edges and broken seams around the PLAY cap ring. Make the close-up surfaces clean: weld or merge the seams, add smooth shading/subdivision or bevel modifiers where the camera is near, and fix the torn cap-ring rim. The visor and antenna tips in the Reaction shot must also read clean (no jagged star tips).
3. Render quality. 12 Eevee samples on CPU llvmpipe left the image noisy. Try the NVIDIA GPU: Blender -b with Eevee on the NVIDIA EGL device (or Cycles with CUDA/OptiX), at least 64 samples, motion blur on and shallow depth of field kept. If the GPU path fails inside the scope, record why and fall back to the best CPU setting that fits about 90 min of wall time.

## Deliverables (write surface: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/cine2 only; copy what you need from cine/)
- cine2/take.mp4 (1080p24, same 288 frames and cuts as cine/take.mp4), contact-sheet.png, before/after crops of each defect (cine vs cine2, same frame), RESULT.md with measured values.
- cine2/REVIEW_blind.mp4: cine/take.mp4 vs cine2/take.mp4 labelled only X/Y in random order, key in cine2/KEY_operator.json only.
- cine2/check.sh positive (rc 0): decode 1920x1080, 24 fps, 288 frames, same cut frames; the head-body gap mask (dark pixels between dome and body in the declared close-shot frames) is below a stated px count and at least 80% smaller than in cine; edge raggedness in the contact crop (for example a gradient/edge-noise metric) improves by a stated margin; image noise in a flat wall patch is lower than in cine. Negative (rc 1): the cine take itself on the gap check; a single-sample render on the noise check.

## Constraints
- Feature freeze: no installs or new models, 0 paid calls. Blender -b only, never display :0.
- Every Blender run inside systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0, nice 15, MemAvailable >= 20 GiB before launch. GPU use is allowed but keep it to one Blender job at a time.
- Kill only exact PIDs you started. Never commit. cine/, incumbent and performance/ are read-only.
