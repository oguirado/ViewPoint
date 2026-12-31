# SN-VIEW-U9 · A reaction worth holding on (Astra next-phase unit U9)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1201/ASTRA_NEXT_STRATEGY.md, row U9, plus "Execution and acceptance".

Incumbent: the U8B lane /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u8b (U6 performance + U8 ignition light). If view-u8b has no RESULT.md with PASS_TECHNICAL and take.mp4, stop and report; do not build on U7 or U8 (U7 was dropped by the operator).

Read-only inputs: view-u8b, view-u6, view-u5 (LAYERS.json, overlap.py: antenna follow-through), view-u4 CUTS.json/cut_rules.py, view-u1b scene_adapter.py/rig_contract.py/face_axis.py, view-u2 view.py/VIEW.md, sound/CUES.json.

Goal: from ignition to the end, GemDroid must look surprised by what it switched on, readable on first viewing at delivery crop and normal speed. One clear acting choice: recoil from the lit CRT, then lean back toward it in curiosity. Shoulders and body silhouette carry the change, not only the antenna. Invisible changes are worthless: the operator could not tell U6 from U7 apart, so aim for silhouette-level displacement against the set. Keep the existing Reaction camera, release, hop landing and sound cues; the antenna follows the body via the U5 overlap method; the face stays readable.

Method: key the recoil and recovery around the existing release and landing; check order ignition -> recoil -> recovery, body displacement against fixed set geometry, silhouette separation, landing sync, antenna settling. Set each threshold from the incumbent and the named negatives before judging.

Gates: check.sh positive 0, invalid 2, negative 1 with each control rejected for its own reason:
- torso frozen while the antenna stays lively (rejected for missing body action);
- recoil starts before ignition while the final pose is kept (rejected for reversed cause and response).
Audio byte-identical to the incumbent; frames before ignition match the incumbent.

Deliverables: take.mp4 (288 frames, 1080p24), contact-sheet.png from ignition to the end, REVIEW_blind.mp4 (U8B vs U9, whole ending, counterbalanced, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, successful factory receipt tied to the reviewed candidate.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only.
