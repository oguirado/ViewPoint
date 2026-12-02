# SN-VIEW-U4 · Cut continuity (Astra strategy unit U4)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/ASTRA_VIEW_STRATEGY_1130.md, row U4 (line 54). Read that row, and the CTX_*.md reports beside it, first.

Consume the accepted U3 take: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u3. Read its RESULT.md, SHOTS.json, take.blend and shot_geometry.py. Use the U2 view interface for every camera decision: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u2/VIEW.md and view.py. The U1B face-axis and rig contracts stay binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u1b.

Goal:
- On Notice → Approach → Contact, the viewer can anticipate which control GemDroid will press and where the hand will enter.
- Solve the adjoining shots together.
- Around each cut, check the gaze target, the projected direction and the action-axis side.
- Express the cut rules as Datalog-style facts and rules, from the OmniCodex pillar: a cut table, plus derived continuity predicates, evaluated by a small stdlib evaluator.
- A deliberate axis crossing requires a visible re-establishing cue.

Gates:
- check.sh positive must exit 0 on the delivered take.
- check.sh negative must exit 1 on two cases:
  - a reverse angle that passes every single-shot framing check but reverses the reach;
  - a missing target or a degenerate axis, which must return unresolved.
- Every claim is measured.

Deliverables, in the lane:
- take.mp4 (288 frames, 1080p24, U3 audio unchanged);
- CUTS.json (the cut facts);
- contact-sheet.png showing the cut pairs;
- REVIEW_blind.mp4, U3 versus U4 counterbalanced, plus KEY_operator.json;
- RESULT.md and MANIFEST.json.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10–08:45 Europe/Madrid. Use Blender -b only.
- The operator wants notable, visible changes, not invisible micro-detail.
- Keep REVIEW_blind.mp4 at or below 25 MiB.
