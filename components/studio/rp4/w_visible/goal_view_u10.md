# SN-VIEW-U10 · Reaction close-up (Astra phase 1202 unit U10)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1202/ASTRA_NEXT_STRATEGY.md, row U10, plus "Factory and acceptance".

Provisional incumbent: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u9 (U6 performance + U8B light + U9 reaction; all ACCEPTED by Wonder, operator blinds pending). The change is camera-only, so it must port cleanly: write the reframe as a function of the incumbent take.blend (camera transform/lens/cut frames derived from the rig and CRT positions), not hard-coded to U9's pose, so it can be re-applied to U8B or U6 if the operator retains those.

Read-only inputs: view-u9, view-u8b, view-u6, view-u4 CUTS.json/cut_rules.py, view-u1b scene_adapter.py/rig_contract.py/face_axis.py, view-u2 view.py/VIEW.md, sound/CUES.json.

Goal: the Reaction shot becomes a close-up after the hand on PLAY, so the viewer sees what GemDroid feels right after pressing. Visor plus enough shoulder in frame to read the response; eyeline back toward the CRT preserved (no crossing). Keep the existing cut frame, pose, lighting, audio. Must be obvious at normal speed: aim for a large projected-visor increase, not a nudge.

Gates: check.sh positive 0, invalid 2, negative 1 with each control rejected for its own reason:
- incumbent framing restored (rejected by shot scale);
- camera crossing the CRT eyeline while keeping face size (rejected by screen direction).
Also replay inherited face, gaze, cut, ignition and sound predicates. Audio byte-identical to the incumbent; frames before the Reaction cut match the incumbent.

Deliverables: take.mp4 (288 frames, 1080p24), contact-sheet.png of the Reaction shot, REVIEW_blind.mp4 (U9 vs U10, from Contact to the end, counterbalanced, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, successful factory receipt tied to the reviewed candidate, and PORT.md explaining how to re-apply the camera to U8B or U6.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only.
