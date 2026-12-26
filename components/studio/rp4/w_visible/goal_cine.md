# SN-V-CINE — full-look multi-shot cinematography of the GemDroid press (visible-change wave V1)

Operator ruling, 30 Nov ~10:00: stop invisible micro-motion tweaks and make big changes that are visible to his eye. He reviewed a blind video of the incumbent (textured, varied camera) against the clay takes Q1B, STOP and STOP+SETTLE. He saw few improvements and liked the incumbent's camera play. The judge is now his blind preference on a short video; the vision panel is only a technical filter.

Read first:
- /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/incumbent/frozen/takes/run-i58fatf1/ (full look: intake_pbr, look_lod, rig, motion, render/take.blend, render settings; Astra 6/10 REJECT; this is the comparator);
- /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/story-edit/ (4-shot EDL and animatic: establish, approach-press, ...; cuts at 120/408/528);
- /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/short-assembly/ (30 s 1080p clay short assembly, audio stems, captions);
- /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/performance/stop/ (best keyed motion so far: the hand press drives the button, the screen lights at contact) and /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/performance/settle/ (pelvis-settle variant);
- /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/layout/CAMERAS.json and RESULT.md (camera framing metrics).

## Goal
Produce one full-look take of the same story beat (GemDroid notices the dark CRT, walks to it, presses PLAY with its hand, the screen lights up, GemDroid reacts) that a viewer immediately reads as a more professional, more cinematic piece than the incumbent. The changes must be large and visible, not sub-pixel.

Required, all on the FULL LOOK (the incumbent's textured GemDroid, PBR set, lighting), never clay:
1. Camera language. At least 4 shots with motivated cuts. Suggested set: an establishing wide; a tracking medium on the approach; a close insert on the hand meeting the PLAY button (the cap visibly depresses); an insert of the screen switching on; a reaction close-up of the visor and antennas lit by the screen glow. Use real lens choices (focal length per shot, shallow depth of field on inserts), gentle camera moves (dolly or push-in, no shake) and keep the 180-degree rule. Match action across the cuts.
2. Light as storytelling. The room starts dim and cool. The screen's switch-on is a practical light source that warms and brightens GemDroid's face and the set in the reaction shot. Add a key/fill/rim setup that separates the character from the background.
3. Motion. Reuse the STOP keyed performance (hand press drives the button, the screen lights at contact) retargeted onto the textured GemDroid. Do not tune micro-motion. Where a shot exposes a stiff pose (for example a frozen hold), cover it with framing or the cut rather than with new keys. Add at most a few clearly visible acting beats that read on screen: a head tilt when noticing the dark screen, an anticipation lean before the press, and a small happy bounce or antenna wiggle on the reaction.
4. Duration 10-20 s at 24 fps, 1920x1080 delivery. Render with the incumbent's engine and settings class, so that the comparison is about direction, not noise.

## Deliverables (write surface: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/cine only)
- cine/take.mp4 (H.264, 1080p24), cine/contact-sheet.png (one frame per shot), cine/SHOTS.json (per shot: frames, camera name, focal length, move, purpose), and the scene .blend files plus the build script.
- cine/REVIEW_blind.mp4: the incumbent take and the new take, labelled only X/Y in random order, each shown once in full; the key goes in cine/KEY_operator.json (not in the video and not in RESULT.md).
- cine/check.sh positive (rc 0):
  - decode to EOF at 1920x1080, 24 fps and the declared frame count;
  - at least 4 distinct cameras used, each cut at a frame that SHOTS.json declares;
  - a measurable luminance rise on GemDroid's face region in the reaction shot after the screen switches on;
  - the PLAY cap depression is visible in the insert, as an area change of at least a stated px count;
  - no frame is fully black or white, and no missing frames.
- cine/check.sh negative (rc 1): a single-camera render; a reaction shot without the screen-light rise; a dropped frame.
- RESULT.md with the measured values, render wall time and the honest limits.

## Constraints
- Feature freeze: no new models or installs, 0 paid provider calls. Blender -b only, never on display :0.
- Every Blender run goes inside systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0, nice 15, with MemAvailable at least 20 GiB before each launch. No renders between 00:10 and 08:45 Europe/Madrid.
- Keep the render budget reasonable: if a full-quality render would take more than about 90 min of wall time, lower the samples and denoise, and state this.
- Kill only exact PIDs you started. Never commit. Do not touch the incumbent, performance/ or review-protocol/ files (read only).
