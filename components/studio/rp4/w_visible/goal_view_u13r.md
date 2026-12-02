# SN-VIEW-U13R · Reach again, then reconsider (Astra replan 1202b unit U13R)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1202b/ASTRA_NEXT_STRATEGY.md, row U13R plus "Sound and blind construction".

Provisional incumbent: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u12r (348 frames: U11 + CRT insert + 36-frame return angle with hand and PLAY cap in crop; Wonder ACCEPT, operator and REA pending). Write the phrase as a function of the incumbent rig, PLAY cap and return camera so it ports (PORT.md).

Read-only inputs: view-u12r (scene.py, PORT.md, evidence/), view-u13 (RESULT.md, evidence/play-probe.json: why 10 intervals were too few), view-u11, view-u9 acting.py, view-u5 LAYERS.json/overlap.py, view-u1b scene_adapter.py/rig_contract.py, view-u2 view.py/VIEW.md, sound/CUES.json.

Goal: in the return angle GemDroid reaches toward PLAY, stops visibly short of the cap, then withdraws and settles: the viewer expects another press, then sees it change its mind. Hand clearly separated from the torso in the crop; eased motion readable at normal speed. Preflight first: required vs available intervals, projected hand travel, hand/torso separation, minimum cap clearance; HOLD with those measurements if any phase is unreadable or contact would occur.

Gates: check.sh positive 0, invalid 2, negative 1 with each control rejected for its own reason:
- reach occluded behind the torso with the same world-space motion (fails visibility);
- PLAY depressed again (fails contact).
Runtime and audio identical to the incumbent (no new click or gesture Foley); frames before the return angle match the incumbent; inherited predicates replay.

Deliverables: take.mp4 (348 frames, 1080p24), contact-sheet.png of the return angle, REVIEW_blind.mp4 (U12R vs U13R, return angle, counterbalanced, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, PORT.md, successful factory receipt tied to the reviewed candidate.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only.
