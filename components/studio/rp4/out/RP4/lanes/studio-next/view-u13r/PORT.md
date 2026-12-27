# Port the return-angle performance

Run `./port.sh view-u12r` with the selected sibling lane name or its absolute path. The port verifies the lane's technical receipt and `take.blend`, then resolves the evaluated PLAY cap, right-arm chain and the active `CINE G · Return to PLAY` camera. It writes the resulting scene, quarter-frame preflight and independent controls under `.runtime/ports/<lane>/`.

`phrase.py` exposes `make_phrase(scene, first, last, camera, contact_frame, normal_gap, lateral, vertical)` and `bake(scene, channel_rows, first)`. The wrist carries the original press orientation into the reach. The target uses the cap face normal, the cap lateral axis facing screen-right and the evaluated cap height. Boundaries are measured from the selected return cut. The rest pose and all earlier frames come from the selected scene. The hand pauses at the target, withdraws along the eased path and settles at the retained pose. The port uses the original cap actuation solely as a negative control.

If the original U11 ending survives, run `./port.sh view-u11`. It rechecks the supplied U13 observation against the selected scene and reports its 10 available intervals against the 35-interval phrase requirement [MEASURED]. A new edit needs a named return camera, sufficient intervals after that cut and a fresh separation and clearance preflight. If its framing changes, re-fit the target offsets in the cap basis and repeat the controls.

`./run.sh` builds the provisional U12R comparison. A different edit requires its own picture prefix, unchanged decoded mix, rerendered return and inherited predicate replay. Review the exact counterbalanced `REVIEW_blind.mp4` using REA `visible_difference` with `KEY_operator.json` withheld. Operator preference determines promotion. A tie keeps the retained cut.

This port covers the supplied SN-VIEW-U13R rig, cap and return-camera contract.
