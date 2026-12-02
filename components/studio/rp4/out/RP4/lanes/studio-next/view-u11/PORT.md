# Port the Reaction eye animation

From this lane, run the command for the take the operator retains.

```bash
./port.sh view-u10
./port.sh view-u9
./port.sh view-u8b
./port.sh view-u6
```

The port requires the selected take's `PASS_TECHNICAL` factory receipt and verifies its `take.blend` and `take.mp4` hashes. It saves the variant to `.runtime/ports/<lane>/take.blend` and records its geometry gate in `.runtime/ports/<lane>/evidence/pose-gate.json`. The selected lane supplies the camera, head and body movement, light, cut and sound timing.

`eyes.solution(scene, mode)` uses the selected rig's ocular joints, the PLAY cap, the observer-facing CRT glass and the visor surface. It opens at the PLAY side of the eye sockets, moves across the visor from Reaction +3 to +11 frames [TARGET], and updates the binocular aim against the same physical screen through the settle. The lens and recess follow the local visor curvature together. The port verifies that the new eye travel reads in the selected framing. A rejected scene remains a diagnostic. Check the gate before reusing a port.

Pair any approved port with the selected lane's own source video and audio. Render and verify the port's Reaction frames at that lane's delivery crop. Run the inherited predicate and media checks again, including decoded prefix and AAC packet equality, before making a new blind.

The X/Y 14 [TARGET] blind in this lane uses the provisional U10 incumbent. This procedure covers the supplied SN-VIEW-U11 inputs.
