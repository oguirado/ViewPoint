# SN-VIEW-U4 fix round (1 Dec)

Continue in the existing lane `out/RP4/lanes/studio-next/view-u4`. The original goal `w_visible/goal_view_u4.md` stays binding.

Measured by the orchestrator, 10:14–10:34. RAM admission passed three times: production-6, -7 and -8 had 21.8–24.5 GiB projected. Each time Blender then failed with rc 9:
```
File ".../view-u4/cut_rules.py", line 51, in framing_failures
    if record["frame"] <= 207 and record["play_center"]["first_hit"] not in CAP_MESHES:
NameError: name 'CAP_MESHES' is not defined
```
(called from scene.py:363 `select(outgoing)` → scene.py:255). Other attempts were refused by RAM admission; the host is shared, and headroom fell as low as 2.9 GiB.

Task:
1. Fix the NameError. Define or import CAP_MESHES from the scene's real PLAY-cap mesh names, which you read from take.blend or the U1B facts. Never hard-code a guess.
2. Look for the same class of defect (undefined names) across cut_rules.py, scene.py, gate.py and media.py. Run `python3 -m pyflakes` or `python3 -m py_compile` with a stub `bpy` where possible.
3. Run `./run.sh`. If RAM admission refuses, wait and retry: up to 6 tries, 5 minutes apart. Report exactly what ran.
4. Positive must exit 0. Negative must exit 1, rejecting both the reverse angle that reverses the reach and the unresolved case (missing target or degenerate axis).
5. Deliver take.mp4, CUTS.json, contact-sheet.png, REVIEW_blind.mp4 (≤25 MiB) and KEY_operator.json. Update RESULT.md with measured values only.
