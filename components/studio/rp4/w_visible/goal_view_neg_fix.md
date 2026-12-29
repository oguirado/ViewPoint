# SN-VIEW-NEG fix round (1 Dec)

Continue in the existing lane `out/RP4/lanes/studio-next/view-neg`. Keep the original goal (`w_visible/goal_view_neg.md`) binding.

State on this host, measured by the orchestrator at 09:10:
- The render finished with rc 0. All three cases (positive, visor_rotated_toward_arm, asymmetric_eye_centres) have frames/facts/camera.
- `python3 -B assemble.py` exited with rc 0.
- `./check.sh positive` and `./check.sh negative` both exit 2 with the same error: `{"check": "pixel.landmark", "rc": 2, "reason": "positive 0127 visor centroid residual 55.84 px, limit 40.0 px", "status": "HARNESS_ERROR"}`.

Task:
1. Diagnose the cause of the frame-127 positive residual, stating the assumption, the defect class and the action. Candidates include projection, matte group, camera export, an occluded visor, or a wrong limit.
2. Fix it structurally. Do not loosen the limit unless you can show the limit itself is wrong, with measurements.
3. Re-run the checks: positive must exit 0, and negative must exit 1 with the two intended rejections.
4. Run `write_manifest.py`. Update RESULT.md and README.md with measured values only.

Re-render only if it is needed, in the frames that need it, through `scope.py`. That path enforces the RAM floor and the Toro window.
