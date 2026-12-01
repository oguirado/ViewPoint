# SN-VIEW-U5 · Contact and polish (Astra strategy unit U5)

Binding: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/ctx-view/ASTRA_VIEW_STRATEGY_1130.md, row U5 (line 55), plus the CTX_*.md reports beside it.

Consume the accepted U4 lane: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u4. Read RESULT.md, CUTS.json, scene.py, cut_rules.py, take.blend and run.sh. U4's cut table and continuity predicates stay binding, and so do the U1B rig/face-axis contracts and the U2 view interface (/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u2/view.py).

Goal:
- The hand arrives on the PLAY cap, carries the press and releases cleanly.
- Antenna overlap settles through the reaction, while the hand and gaze keep their timing.

Work as professional animation layers:
- Order: blocking → spline → secondary/overlap → polish.
- After each layer, check:
  - cap-relative gap;
  - slip;
  - penetration (BVH);
  - joint bounds;
  - protected events: contact 215 and ignition 219, unless U4 moved them.
- Keep a replayable checkpoint per layer.
- Refine the in-betweens around contact.

The operator wants notable, visible changes. A polish nobody can see is worthless, so make the contact and the antenna overlap readable at playback speed.

Gates:
- check.sh positive must exit 0.
- check.sh negative must exit 1 on three cases, plus one control kept:
  - the hand touches the bezel instead of the cap;
  - the hand tunnels between keyed poses;
  - the hand slides under an otherwise attractive polish pass;
  - the rigid-antenna control.

Deliverables:
- take.mp4 (288 frames, 1080p24, audio unchanged from U4);
- contact-sheet.png showing the contact frames;
- the layer checkpoints and LAYERS.json;
- REVIEW_blind.mp4 (U4 vs U5, counterbalanced, ≤25 MiB) and KEY_operator.json;
- RESULT.md and MANIFEST.json.

Constraints:
- Every Blender run goes through scope.py: MemoryHigh 6G, MemoryMax 8G, swap 0, nice 15, MemAvailable floor 20 GiB, no CPU renders 00:10–08:45 Europe/Madrid. Blender -b only.
- The host is shared, so RAM admission may refuse. Write run.sh so it resumes (skipping finished phases), retry up to 6 times 5 minutes apart, and report exactly what ran.
- Before rendering, check every script with py_compile and a pyflakes-style scan for undefined names. U4 lost three admitted renders to a NameError.
