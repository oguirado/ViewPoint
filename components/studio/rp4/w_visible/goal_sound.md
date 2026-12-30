# SN-V-SOUND — sound design and score for the GemDroid short (visible/audible-change wave V1)

Operator ruling 30 Nov: only big, noticeable improvements toward a professional animation studio; his blind preference judges. Every take so far is silent. Sound is one of the largest perceived-quality levers in animation.

Picture lock: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/face/take.mp4 (Carbon ACCEPT; 1080p24, 288 frames, cuts 55/203/222/240, contact 215, CRT ignition 219, reaction hop with antenna wiggle after 240). Read /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/face/SHOTS.json, RESULT.md and evidence/scene-positive.json for exact event frames. Existing licence-clean stems from the clay short: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/short-assembly/stems/ (crt.wav, door.wav, play.wav, room.wav, steps.wav) and its assembly code; check their provenance in /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/short-assembly before reuse.

## Goal
A finished mix that makes the 12 s short feel like a studio piece:
1. Room tone and a soft low ambience under the dim cool room.
2. Foley synced to picture: footsteps on each visible foot contact in Notice and Approach (light robotic, small servo whirr on limb moves), the PLAY button click at 215 with the cap bottoming, the CRT power-up (thump, rising whine, static crackle) from 219, the hop landing and a springy antenna "boing" on the wiggle.
3. A short musical cue: a sparse, curious motif in the dark part that resolves into a warm, happy sting at ignition and the reaction. It must be original and generated procedurally in code (synthesis with numpy/scipy or an existing on-host synth; no downloads, no models, no sample packs of unknown licence).
4. Mix to broadcast-friendly loudness: integrated about -16 LUFS (stereo web), true peak at most -1 dBTP, dialogue-free. Music ducks under the key foley hits.

## Deliverables (write surface: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/sound only)
- sound/take.mp4: the face picture, bit-identical video stream (copy, no re-encode), plus AAC 48 kHz stereo audio of exactly 12.000 s.
- sound/stems/ (ambience, foley, music as WAV 48 kHz), sound/CUES.json (each cue: frame, time, stem, description), sound/generate.py, RESULT.md with measured loudness and sync values and a provenance table for every sound (synthesized here, or reused from short-assembly with its stated origin).
- sound/REVIEW.mp4: the silent face take followed by the sound take (labelled "silent" and "sound"; not blind, since sound is obvious).
- sound/check.sh positive (rc 0): video stream hash equals face/take.mp4's video stream; audio 48 kHz stereo, duration 12.000 s within 1 frame; integrated loudness within -16 +/- 1.5 LUFS and true peak <= -1.0 dBTP (ffmpeg ebur128/loudnorm measurement); onset detection finds the button click within 1 frame (42 ms) of frame 215 and the CRT onset within 1 frame of 219; no digital clipping. Negative (rc 1): a click shifted 4 frames; a mix at -6 LUFS; a re-encoded video stream.

## Constraints
- Feature freeze: no installs, downloads or models; 0 paid calls. Use ffmpeg and Python already on the host.
- Heavy processes inside systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0, nice 15. Kill only exact PIDs you started. Never commit. face/, cine*/, short-assembly/ are read-only.
