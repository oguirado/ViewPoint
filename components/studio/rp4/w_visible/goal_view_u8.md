# SN-VIEW-U8 · Ignition reaches the actor (Astra next-phase unit U8)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1201/ASTRA_NEXT_STRATEGY.md, row U8, plus its "Execution and acceptance" section.

Incumbent: the accepted U7 lane /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u7 (the operator accepted the newer take in blind X/Y 6-9; X/Y 10 is pending; rebase if he prefers U6). Read its RESULT.md, run.sh, scene setup and take.blend. Also binding, read-only: view-u5 (LAYERS.json, overlap.py), view-u4/CUTS.json and cut_rules.py, view-u1b/scene_adapter.py, rig_contract.py, face_axis.py, view-u2/view.py and VIEW.md, sound/CUES.json. All under /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/.

Goal: from the dark CRT through Reaction it must be clear that this screen has lit this character. Light from the CRT falls on the screen-facing hand and visor once ignition happens (frame 219), and after the cut it comes from the same world direction. It must read at delivery crop and normal speed; invisible changes are worthless. The visor stays readable.

Method (factory build -> render -> diff loop):
- Drive a localized light contribution from the factory ignition event (no hand-placed per-shot cheats). Hold performance, cameras and sound fixed; audio byte-identical to U7.
- Compare named surface patches (screen-facing hand, visor, chest) before and after ignition in the final render, using object/material ID passes. An unlit reference patch must keep the room exposure.
- Verify direction continuity across the Contact -> Ignition -> Reaction cuts through the view-u2 view module.
- Set each threshold from the incumbent and the named negatives before judging the candidate.

Gates:
- check.sh positive exits 0, invalid input exits 2.
- check.sh negative exits 1, each control rejected for its own reason:
  - a whole-frame exposure lift matched to the same average brightness (rejected by surface);
  - the key moved to the opposite side on Reaction (rejected by direction);
  - the light switched on before ignition (rejected by onset).

Deliverables: take.mp4 (288 frames, 1080p24, audio identical to U7), contact-sheet.png from the dark CRT through Reaction, REVIEW_blind.mp4 (U7 vs U8, same excerpt, counterbalanced, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, and a successful factory receipt tied to the exact reviewed candidate.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only.
