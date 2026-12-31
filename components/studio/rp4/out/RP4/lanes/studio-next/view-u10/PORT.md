# Port the Reaction close-up

Run from the [U10 lane](.). The source directories are [view-u8b](../view-u8b) and [view-u6](../view-u6).

```bash
./port.sh view-u8b
./port.sh view-u6
```

Each command verifies the selected lane's successful factory receipt and exact `take.blend` and `take.mp4` hashes. It writes the resulting scene and its geometry gate under `.runtime/ports/view-u8b/` or `.runtime/ports/view-u6/`. Each output directory has a `take.blend` and `evidence/pose-gate.json` tied to the source scene hash.

`build_scene.py` derives the Reaction marker from `view-u4/CUTS.json` and samples the retained rig, visor, eyes, shoulder surfaces and CRT across that shot. `camera.py` computes a static same-side camera and fits its lens and focus to those samples. It calibrates a reflected camera against the selected incumbent, then saves and reopens the port to replay contact, gaze, alignment, ignition, and continuity. The port preserves the selected scene’s CRT lighting and antenna beat offsets. U9 verifies exact rebounds on the sound targets. Each alternate compares those offsets directly to its own retained rig.

For a new review, use the retained lane's own `take.mp4` as the splice and audio source. Render the port's Reaction frames and replay the picture-prefix and AAC packet equality checks against that same source. The X/Y 13 [TARGET] review in this directory is paired with U9.

This port procedure covers the supplied SN-VIEW-U10 inputs.
