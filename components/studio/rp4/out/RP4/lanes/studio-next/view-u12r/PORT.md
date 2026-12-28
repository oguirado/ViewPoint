# Port the CRT insert and return

Run the port from this lane after an operator decision. Replace `view-u11` with the retained lane.

```bash
./port.sh view-u11
```

The port verifies the selected lane's exact technical receipt and evaluates its terminal CRT gaze. It derives the insert from `CRT Screen` and the return from the evaluated PLAY cap, right-hand pad, visor and Reaction camera. It holds if the glass guard band is occluded or the return loses hand or cap coverage. The new cameras stay on the retained shot's actor/CRT axis side for the return. The insert shows the front glass.

A passing port writes `take.blend`, `projection.json` and `gaze.json` under `.runtime/ports/<lane>/`. The chosen scene supplies the original cameras, rig, cut timing and animated phosphor socket. The triangle adds emission color to the front glass through that socket. The inherited U8B spill still follows the original emission-strength animation. The added cameras enter after the final incumbent frame.

For X/Y 15 [TARGET], `./run.sh` builds the delivery against the provisional U11 take. Use a changed incumbent's own picture and presented audio for its delivery. Repeat the pilot, inherited predicate replay, rendered media checks and REA `visible_difference` gate before taking a new blind to the operator. Supply only the exact blind media to REA. Keep `KEY_operator.json` with the operator until preference or tie is recorded.

The audio extension reuses the sound generator's room-air, transformer, CRT and chord synthesis, followed by a resolved fade. The splice uses the selected audio track's presentation boundary. This port covers the supplied SN-VIEW-U12R scene and sound contract.
