# SN-VIEW-U11 · The eyes find the screen (Astra phase 1202 unit U11)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1202/ASTRA_NEXT_STRATEGY.md, row U11, plus "Factory and acceptance".

Provisional incumbent: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u10 (U9 acting + U8B light + U10 Reaction close-up; Wonder ACCEPT, operator blinds pending). Write the eye animation as a function of the incumbent rig/CRT positions so it ports to other retained takes (PORT.md, like view-u10).

Read-only inputs: view-u10 (camera.py, PORT.md, metrics.py), view-u9 (acting.py), view-u1b scene_adapter.py/rig_contract.py/face_axis.py, view-u2 view.py/VIEW.md, view-u3 (eye patches, gaze), sound/CUES.json.

Goal: in the Reaction close-up GemDroid's eyes visibly leave the hand/PLAY region, travel to the lit CRT and hold there through the body settle. Broad, readable eye travel at normal speed in the delivered crop; invisible eye nudges are worthless (the operator could not see U7's subtle change). Head, body, light, camera, audio fixed.

Gates: check.sh positive 0, invalid 2, negative 1 with each control rejected for its own reason:
- eyes frozen while head motion is kept (rejected for missing eye travel);
- eyes travelling the same distance and timing to the opposite destination (rejected by target direction).
Replay inherited face, gaze, eye-to-visor separation, cut, ignition and sound predicates. Audio byte-identical; frames before Reaction match the incumbent.

Deliverables: take.mp4 (288 frames, 1080p24), contact-sheet.png of the Reaction shot, REVIEW_blind.mp4 (U10 vs U11, Contact to end, counterbalanced, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, PORT.md, successful factory receipt tied to the reviewed candidate.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only.
