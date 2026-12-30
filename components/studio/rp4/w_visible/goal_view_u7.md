# SN-VIEW-U7 · Brake and commit to PLAY (Astra next-phase unit U7)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_strat_next_1201/ASTRA_NEXT_STRATEGY.md, row U7, plus its "Execution and acceptance" section.

Provisional incumbent: the accepted U6 lane /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u6 (operator blind verdicts pending; rebase if he prefers another take). Read its RESULT.md, BONEMAP.json, retarget.py, stride.py, run.sh and take.blend. Also binding, read-only: view-u5 (contact layers, LAYERS.json), view-u4/CUTS.json and cut_rules.py, view-u1b/scene_adapter.py, rig_contract.py, face_axis.py, view-u2/view.py and VIEW.md, sound/CUES.json. All under /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/.

Goal: from the last Approach step through Contact, GemDroid visibly arrives and chooses to press. Travel slows over the supporting leg, the chest settles into a readable pose, then the hand leaves that pose for PLAY with the reach emerging from the shoulder. It must read at delivery crop and normal speed; invisible micro-motion is worthless.

Method (factory build -> render -> diff loop):
- Own only the last Approach step, upper-body braking and the reach preparation. U6's stride before it and everything from contact on stay as U6/U5.
- Shape root spacing into the final plant (deceleration, not a single-key stop).
- Protected cues stay: final footfall, gaze hold, cut, press at 215, ignition at 219, Foley timing; audio byte-identical to U6.
- Check deceleration against fixed scenery, chest-to-wrist timing in the delivered crop, incoming wrist direction across the cut, and pad-to-cap travel through release.
- Set each new threshold from the incumbent and its named negatives before judging the candidate.

Gates:
- check.sh positive exits 0, invalid input exits 2.
- check.sh negative exits 1, each control rejected by its own timing check:
  - the root coasts at constant speed and stops on a single key;
  - the wrist launches before the body takes weight, with the same contact pose and click.

Deliverables: take.mp4 (288 frames, 1080p24, audio identical to U6), contact-sheet.png of last step through contact, REVIEW_blind.mp4 (U6 vs U7, last step through Contact, counterbalanced, matched excerpt, <=25 MiB) with KEY_operator.json, RESULT.md, MANIFEST.json, and a successful factory receipt tied to the exact reviewed candidate.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10-08:45 Europe/Madrid. Blender -b only, never a display.
- The host is shared and RAM admission may refuse: run.sh must resume (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran. If admission refuses, still finish check.sh so it does not return 2 for missing inputs when the scripts are ready.
- Before any render, every script passes py_compile and an undefined-names scan.
- Accepted lanes stay read-only. Local models only.
