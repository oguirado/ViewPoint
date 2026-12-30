# SN-VIEW-U12R · The screen answers (Astra replan 1202b unit U12R)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1202b/ASTRA_NEXT_STRATEGY.md, row U12R plus "Sound and blind construction"; background in w_strat_next_1202/ASTRA_NEXT_STRATEGY.md.

Provisional incumbent: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u11 (Wonder ACCEPT, operator blinds pending). Write the insert, triangle, return camera and audio extension as functions of the incumbent scene so they port (PORT.md).

Read-only inputs: view-u11, view-u10 (camera.py, PORT.md), view-u12 (RESULT.md, evidence/visibility.json, hold-receipt.json: the measured reason the screen was not visible), view-u13 (evidence/play-probe.json: PLAY and pad projection), view-u8b scene.py (phosphor socket, spill), view-u4 CUTS.json/cut_rules.py, view-u2 view.py/VIEW.md, sound/ (generate.py, CUES.json, RESULT.md, check.sh).

Goal: keep the incumbent unchanged through frame 288, then append about 24 insert frames of the CRT front glass where a large PLAY triangle is clearly recognisable at normal speed, then about 36 closing frames on a return angle where the hand and the PLAY cap are both in the crop (this prepares U13R). The insert comes after the gaze lands on the CRT. Extend the sound procedurally (room air, transformer, CRT buzz, score sustain/resolve, moved fade), preserving every decoded cue onset (PLAY 215, ignition 219) and trimming the 512 AAC padding samples by presentation timestamps; check join, loudness and peaks.

Preflight first: project the triangle and the return-angle hand/cap into the delivery crop and stop with measurements (HOLD) if the outline merges with the trim, is not recognisable at speed, or the return hides the hand.

Gates: check.sh positive 0, invalid 2, negative 1 with each control rejected for its own reason:
- equal-brightness uniform phosphor (fails recognition);
- intact symbol before contact (fails causality);
- return angle hiding the pad (fails closing coverage).
Frames 1-288 and their audio match the incumbent; inherited predicates replay.

Deliverables: take.mp4 (about 348 frames, 1080p24), contact-sheet.png of insert and return, REVIEW_blind.mp4 (U11 vs U12R, same Contact entry, native speed, matched gain and crop, counterbalanced, shorter ending not padded, durations and labels concealed, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, PORT.md, successful factory receipt tied to the reviewed candidate.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only.
