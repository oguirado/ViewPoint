# SN-VIEW-NEG — rendered negative fixtures for the Vision SDK (REA M1 receipt, unit U11)

ViewPoint_REA's Vision SDK (design: /home/OPERATOR/Documentos/construct-rescate/build/rea/out/vision-sdk-1130/VISION_SDK_CONTRACT.md and UNITS_VISION_SDK.md, read U11 there) needs two RENDERED negative fixtures from us, each with matched pixels, facts, camera and occurrence: visor_rotated_toward_arm and asymmetric_eye_centres. Today these negatives exist only as scene-level controls in /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u1b/check.py (face_axis.visor_forward and face_axis.eye_mirror); no pixels.

Read first: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u1b (check.py, face_axis.py, scene_adapter.py, rig_contract.py, rest-frame.json, facts/, take.blend), /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u2/view.py + VIEW.md, the REA contract files above, and /home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/REA_REVIEW_CONTRACT.md.

## Do
- From view-u1b/take.blend build three variants with the identical performance, cameras and lighting: positive (view-u1b as is), visor_rotated_toward_arm (visor and eyes rotated 30 deg about the head up axis toward the right arm, as in the scene control), asymmetric_eye_centres (one eye offset as in the scene control).
- Render a matched sample of frames for each variant at 1920x1080 with the delivery camera of that frame (at least frames 29, 127, 145, 181, 240, 259, plus a front orthographic calibration frame), and an Object Cryptomatte / object-index pass for each frame.
- For every rendered frame export facts in the view-u1b facts format (bones, eye centres and axes, visor centre, targets), the camera (world-from-camera, intrinsics, sensor fit, crop; through view.py) and an occurrence record: which defect is present, its measured value (deg or mm) and the projected pixel location/bbox of the visor and each eye.
- Pixel match: outside the visor/eye region the negative frames must match the positive frames (state the metric and the measured max difference).

## Deliverables (write surface: /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-neg only)
- view-neg/<variant>/frames/NNNN.png, passes/NNNN.exr (or png ID), facts/NNNN.json, camera/NNNN.json, occurrence.json; view-neg/MANIFEST.json with sha256 of every file; README.md describing the fixture schema for REA; RESULT.md with measured values.
- check.sh positive (rc 0): the positive variant passes face_axis.visor_forward and eye_mirror on the exported facts; each negative fails exactly its own named check and passes the other; pixel match outside the defect region within the stated bound; projected landmark vs ID-pass centroid within a stated px. Negative (rc 1): a fixture whose occurrence.json names the wrong defect; a fixture with mismatched camera (frame offset).

## Constraints
- Feature freeze, 0 paid calls, Blender -b only, never display :0. Every Blender run in systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0, nice 15, MemAvailable >= 20 GiB. Another unit (SN-VIEW-U3) may be rendering: run one Blender job at a time and respect admission.
- Kill only exact PIDs you started. Never commit. Other lanes read-only.
