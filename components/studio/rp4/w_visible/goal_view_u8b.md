# SN-VIEW-U8B · Ignition light on the operator incumbent (port of accepted U8 onto U6)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1201/ASTRA_NEXT_STRATEGY.md, row U8, plus "Execution and acceptance".

Operator decision (verbatim file /home/OPERATOR/Documentos/construct-rescate/build/resume1123/quotes/operator_blind_1201.txt): X/Y 10 U6 vs U7 was a tie, so U6 stays the incumbent and U7 is dropped. The accepted U8 lane (/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u8) put its CRT light on top of U7. This unit ports that verified light onto the incumbent U6 (/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u6), unchanged in method and gates.

Read-only inputs: view-u6 (incumbent: RESULT.md, run.sh, take.blend, scene setup), view-u8 (scene.py, contract.py, measurements.py, verify.py, check.sh, RESULT.md, evidence/), plus view-u5 LAYERS.json/overlap.py, view-u4 CUTS.json/cut_rules.py, view-u1b scene_adapter.py/rig_contract.py/face_axis.py, view-u2 view.py/VIEW.md, sound/CUES.json.

Goal: identical look of U8's ignition light (CRT spill driven by the animated phosphor socket, on at frame 219, same world direction across the cuts, visor readable) on the U6 performance. Reuse U8 code by copying it into this lane; do not rewrite what works. Re-derive every threshold from U6 and the named negatives (U6's pose differs from U7's: hand, visor and chest patches must be re-measured, not copied).

Gates: same as U8. check.sh positive 0, negative 1 with the three U8 controls each rejected for its own reason (whole-frame exposure lift by surface, opposite-side key on Reaction by direction, light before ignition by onset), invalid 2. Audio byte-identical to U6. Frames before ignition must match U6 decoded pictures.

Deliverables: take.mp4 (288 frames, 1080p24), contact-sheet.png, REVIEW_blind.mp4 (U6 vs U8B, same excerpt, counterbalanced, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, successful factory receipt tied to the reviewed candidate.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only.
