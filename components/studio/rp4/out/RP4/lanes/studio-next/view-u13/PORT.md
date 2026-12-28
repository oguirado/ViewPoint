# Port the closing reach to the retained take

`HOLD_INSUFFICIENT_CLOSING_HOLD`. Run `./run.sh` to reproduce the pinned U11 timing and cap-visibility preflight.

On a newly retained take, resolve start and end from its terminal acting hold. Resolve the firing hand with `view-u5/contact.py` and the evaluated cap face with `view-u1b/rig_contract.py`. Use the retained Reaction camera through `view-u2/view.py`. Measure the cap's first-hit exposure and the hand's distance below crop before authoring. Replay the timing check with the new take's own press-distance and hand-speed references.

If those preconditions pass, express the aim and stopping distance in the evaluated PLAY cap's local coordinates. Bake the right-arm and torso offsets from the selected rig's incumbent pose, within that take's closing hold. Use separate reach, pause and withdrawal beats. Check the actual projected hand against the torso and evaluate the pad, cap travel and prop intersections throughout the phrase. The render gates require a world-motion-matched occlusion control and a separate second-press control, both tied to the exact candidate.

Preserve the selected take's run time, earlier decoded frames, original PLAY press, eyes, ignition and sound. Verify audio packet hashes and decoded PCM against the retained source before producing the counterbalanced Reaction-to-end blind and sealed key.

This contract covers the supplied SN-VIEW-U13 inputs.
