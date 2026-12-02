# SN-VIEW-U12 · PLAY gets an answer (Astra phase 1202 unit U12)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1202/ASTRA_NEXT_STRATEGY.md, row U12, plus "Factory and acceptance".

Provisional incumbent: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u11 (U9 acting + U8B light + U10 close-up + U11 eyes; Wonder ACCEPT, operator blinds pending). Write the screen content as a function of the CRT glass and ignition event so it ports (PORT.md).

Read-only inputs: view-u11, view-u10, view-u8b (scene.py: phosphor socket, CRT glass), view-u4 CUTS.json/cut_rules.py, view-u2 view.py/VIEW.md, sound/CUES.json.

Goal: after the PLAY press, a large PLAY triangle emerges on the existing CRT glass, recognisable in the delivered crop at normal speed before the cut, and readable again whenever the CRT is in frame afterwards. Keep the ignition spill (U8B light) and every locked channel. If the screen has too little visible time or area in the current cameras to read a symbol, stop and report that measurement instead of moving cameras.

Gates: check.sh positive 0, invalid 2, negative 1 with each control rejected for its own reason:
- equal-brightness uniform phosphor instead of the triangle (rejected by legibility/shape);
- the intact symbol shown before contact (rejected by onset).
Replay inherited predicates. Audio byte-identical; frames before ignition match the incumbent.

Deliverables: take.mp4 (288 frames, 1080p24), contact-sheet.png, REVIEW_blind.mp4 (U11 vs U12, Contact to end, counterbalanced, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, PORT.md, successful factory receipt tied to the reviewed candidate.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only.
