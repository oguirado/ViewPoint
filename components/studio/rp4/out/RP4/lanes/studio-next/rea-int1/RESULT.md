# SN-REA-INT1 · REA oracle replay

**Gate status DISAGREEMENT.** REA and the studio gates agreed on all calibration binding and recorded witness cases. The full gate matched 4 of 14 cases [MEASURED]. Every detector result passed the REA result schema [MEASURED].

| Oracle and inputs | REA pass input / negative input [MEASURED] | Studio evidence and REA finding |
|---|---|---|
| `face_centred` · `view-u1b` / `view-u1` | fail / unknown | The studio neutral check measured 0.000017° [MEASURED]. In U1B frame 127, REA measured a 67.866 px visor-mask centroid error and 5.439 px left-eye error [MEASURED] against 4 px [TARGET]. U1B's original-visor control rejected 71.979° [MEASURED]. The U1 rest frame and posed visor fact are AUSENTE. |
| `gaze_on_target` · `view-u2` / head mount | unknown / unknown | The studio verified matte containment across 20 hold frames [MEASURED]. REA requires a connected reticle mark. At frame 174 the independently observed mark and PLAY matte centroids were 46.493 px apart [MEASURED]. The frozen head mount caused a calibration refusal. The head-mounted render is AUSENTE. |
| `plate_free` and `final_pixel_ownership` · `view-u1` / `face` | unknown / unknown for both | U1 provides saved-render Cryptomatte and dome AOV evidence. Face provides an actual plate and its compositor crop. Independent final-composite contributor and coverage passes are AUSENTE. |
| `contact_reads` · `view-u5` / bezel control | unknown / unknown | PLAY contact begins at frame 215 with a 0.550 mm gap [MEASURED]. Cap travel was 0 mm at contact and 38.000 mm by frame 220 [MEASURED]. Flat hand/cap RGB tags and the bezel control's matching RGB are AUSENTE. The native bezel control recorded 201 triangle intersections with PLAY [MEASURED]. |
| Binding and recorded witness · `view-u2` / lane-local perturbations | pass / fail for both | Native fiducial error rose from 0.111 px to 7.206 and 8.547 px [MEASURED] against 0.35 px [TARGET]. REA returned `projection_mismatch` and `witness_pose_mismatch`. The lane issued a replay witness from U2's manifest-pinned recording. Qualified live evidence is AUSENTE. |

The full recorded run took 27.59 s, the slowest case took 12.44 s and the slowest oracle call took 0.80 s [MEASURED]. The quick limit is 60 s per case [TARGET]. Gate exits were positive 1, deliberate mismatch 1 and invalid invocation 2 [MEASURED]. The exact native receipts, input pins and conversions are in [AGREEMENT.json](AGREEMENT.json). The 15 feedback rows [MEASURED] are in [FEEDBACK_ROWS.jsonl](FEEDBACK_ROWS.jsonl).

The canonical unit row is AUSENTE. The supplied SN-REA-INT1 corpus scopes this report.
