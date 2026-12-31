# SN-V-FACE — make GemDroid's reaction read as emotion (visible-change wave V1)

Operator ruling 30 Nov: only big, visible improvements; his blind preference is the judge. Build on /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/cine2 (Carbon ACCEPT: clean mesh, closed neck gap, 5 shots). Its contact sheet shows the biggest remaining story problem: in the Reaction close-up (75 mm) we see the back/top of the dome and one small square visor, so there is no readable face and no emotion. The payoff of the story (GemDroid is delighted that the screen woke up) is lost.

Read first: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/cine2/ (RESULT.md, SHOTS.json, scripts, take.blend, contact-sheet.png), /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/cine/SHOTS.json, /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/incumbent/frozen/takes/run-i58fatf1/ (read only).

## Change (big and visible; keep the shots before Reaction identical)
1. Face. Give GemDroid a readable face on the camera side of the dome: two eyes (for example glowing visor dots or eye discs) that the audience can read from the 43 mm and 75 mm shots, consistent with the character's design (antennas, green-blue body). Keep it simple and stylised.
2. Reaction staging. Re-stage only the Reaction shot so that the camera sees GemDroid's face three-quarter front, lit warm by the screen. The eyes widen or brighten when the screen ignites, then a happy beat: a small hop or bounce with antenna overlap (the antennas lag and wiggle). Keep the 180-degree rule and the cut at 240.
3. Notice beat. In the Notice shot add a clear head tilt toward the dark screen (the eyes now make the look direction readable).
4. Hold the hand press timing (contact 215, ignition 219) and every shot up to 240 unchanged except the face and the Notice head tilt.

## Deliverables (write surface: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/face only; copy what you need from cine2/)
- face/take.mp4 (1080p24, 288 frames, same cuts), contact-sheet.png, before/after Reaction frames (cine2 vs face), RESULT.md with measured values.
- face/REVIEW_blind.mp4: cine2/take.mp4 vs face/take.mp4 labelled X/Y in random order; key only in face/KEY_operator.json.
- face/check.sh positive (rc 0): decode checks; in the Reaction shot both eyes are inside the frame and visible (projected eye centres inside the image and not occluded, measured from the scene) on at least 90% of its frames; the eye emission or size rises after ignition; the head tilt in Notice exceeds a stated angle; the antenna tips lag the head (phase or overshoot measured); frames before 240 outside the Notice tilt match cine2 within a stated tolerance. Negative (rc 1): cine2 itself (no visible eyes in Reaction); a reaction with rigid antennas.

## Constraints
- Feature freeze: no installs or new models, 0 paid calls. Blender -b only, never display :0.
- Every Blender run inside systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0, nice 15, MemAvailable >= 20 GiB before launch. If the NVIDIA GPU is reachable from the scope, use it for the final render with at least 32 samples; otherwise keep the cine2 CPU settings within about 90 min.
- Kill only exact PIDs you started. Never commit. cine/, cine2/, incumbent and performance/ are read-only.
