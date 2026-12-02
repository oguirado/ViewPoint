# SN-VIEW-U6 · Weight in the walk (Astra next-phase unit U6)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1201/ASTRA_NEXT_STRATEGY.md, row U6, plus its "Execution and acceptance" section.

Provisional incumbent: the accepted U5 lane /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u5 (the operator's blind verdicts X/Y 6-8 are pending; if he later prefers another take, this unit is rebased). Read its RESULT.md, LAYERS.json, scene.py, run.sh and take.blend. Also binding, read-only: view-u4/CUTS.json and cut_rules.py, view-u1b/scene_adapter.py, rig_contract.py, face_axis.py, view-u2/view.py and VIEW.md, sound/CUES.json and sound/evidence/sole-trace.json, performance/stop (STOP is the operator's keyed-motion reference). All under /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/.

Goal: in the Approach, GemDroid visibly carries its body over each planted foot. The feet are below the delivery crop, so the change must read in the visible chest, shoulders and arms: chest moves over support, the free arm answers it. The operator must be able to pick the heavier walk at delivery crop and normal speed. Invisible micro-motion is worthless.

Method (factory build -> render -> diff loop, not side scripts):
- Unpack /home/OPERATOR/Documentos/construct-rescate/build/rp4/assets_dl/quaternius-ual/UAL_Standard.zip (CC0, see PROVENANCE.txt) into your lane. Select a walk action and record its name and sha256. Build and verify a bone map to the GemDroid rig (rest axes, limb lengths) and write it as BONEMAP.json.
- Retarget, then fit stride length to the existing route and the support events to the locked Foley cues (audio stays byte-identical to U5).
- A MediaPipe pose reference is optional and only from rights-cleared local material; otherwise mark it AUSENTE.
- Everything after the final approach step (brake, reach, contact 215, ignition 219, reaction, antenna overlap) stays as U5.
- Replay eye visibility, gaze/PLAY acquisition, U4 cut predicates and U5 contact checks on the final delivery.
- Set each new visible-motion threshold from the incumbent and its named negatives before judging the candidate.

Gates:
- check.sh positive exits 0, invalid input exits 2.
- check.sh negative exits 1, each control rejected for its intended reason:
  - a planted sole slides while the upper-body pose is preserved (support check);
  - correct footwork with the visible chest and shoulder counter-motion frozen (hero-view check).

Deliverables: take.mp4 (288 frames, 1080p24, audio identical to U5), contact-sheet.png of the Approach, BONEMAP.json, REVIEW_blind.mp4 (U5 vs U6 Approach at delivery crop and speed, counterbalanced, matched excerpt, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, and a successful factory receipt tied to the exact candidate in the review.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only. No non-commercial weights.
