# SN-VIEW-U13 · Reach again, then reconsider (Astra phase 1202 unit U13)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1202/ASTRA_NEXT_STRATEGY.md, row U13, plus "Factory and acceptance".

Provisional incumbent: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u11 (U9 acting + U8B light + U10 close-up + U11 eyes; Wonder ACCEPT, operator blinds pending). U12 is on HOLD (screen symbol not visible in the Reaction camera, see view-u12/RESULT.md); do not build on it. Write the phrase as a function of the incumbent rig, PLAY cap and closing hold so it ports (PORT.md).

Read-only inputs: view-u11, view-u10 (camera.py, PORT.md), view-u9 (acting.py), view-u5 (LAYERS.json, overlap.py contact layers), view-u4 CUTS.json/cut_rules.py, view-u1b scene_adapter.py/rig_contract.py/face_axis.py, view-u2 view.py/VIEW.md, sound/CUES.json.

Goal: in the closing hold, GemDroid makes a visible reach toward PLAY, pauses short of contact and withdraws, so the viewer expects another press and then sees it change its mind. Hand clearly separated from the torso in the delivered crop; large readable motion at normal speed (subtle mechanics are invisible to the operator). If the closing hold is too short or PLAY is off-frame in the retained camera, stop and report that measurement instead of moving cameras. Runtime, audio, earlier frames fixed; no new click.

Gates: check.sh positive 0, invalid 2, negative 1 with each control rejected for its own reason:
- the reach hidden behind the torso while preserving world-space motion (rejected by visibility);
- the hand depressing PLAY again (rejected by contact).
Replay inherited predicates. Audio byte-identical; frames before the closing phrase match the incumbent.

Deliverables: take.mp4 (288 frames, 1080p24), contact-sheet.png, REVIEW_blind.mp4 (U11 vs U13, Reaction to end, counterbalanced, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, PORT.md, successful factory receipt tied to the reviewed candidate.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only.
