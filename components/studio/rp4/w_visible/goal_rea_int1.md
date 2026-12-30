# SN-REA-INT1 · Integrate REA's accepted review units as oracles for the studio lanes

REA (ViewPoint_REA front) gave early access to 10 accepted `rea review` units on viewpoint-assembled branch rf/night-1125. Their source is already exported, pinned, into your lane at `rea_src/components/video-rea` (commit bb02af691e, which contains all 10; see rea_src/PIN.txt). Do not use the branch tip (b89db75b98, RV_REVIEW_CLI, still under review). Never write into /home/OPERATOR/Documentos/publish/viewpoint-assembled.

Accepted units: RV_FACTS_VIEW_BRA 4958f2c5c8, RV_MEDIA_SCHEMAS_BRA bb02af691e, RV_NUMBERED_MEDIA_AND_SCHEMAS_BRB d4b287b1e3, RV_FACE_CENTRED_BRA 59d570d295, RV_GAZE_ON_TARGET_BRA c97ee260b4, RV_PLATE_FREE_BRA 8c409cff23, RV_CALIBRATED_INPUT_BINDING_BRB 04a25abf8f, RV_DECLARED_CONTACT_DISPLACEMENT_BRB fa3440815b, RV_RECORDED_CALIBRATION_WITNESS_BRC b559d72445, RV_FINAL_PIXEL_OWNERSHIP_BRC 376b8ad716. Contract: /home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/REA_REVIEW_CONTRACT.md. Our answers: /home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/VISION_SDK_ANSWERS_3D.md.

Goal: a thin adapter `rea_adapter.py` in this lane that runs each accepted REA kind on our existing, already-accepted lanes (read-only, under /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/) and compares REA's verdict with our own gate's verdict on the same input:

| Kind | Must pass on | Must fail on |
|---|---|---|
| face_centred | view-u1b | view-u1 (72° off axis) |
| gaze_on_target | view-u2 | the shifted-gaze / head-mounted eye negative from view-u1/check.sh or view-u2 |
| plate_free / final pixel ownership | view-u1 | face/ (2D head plate) |
| declared contact displacement | view-u5 (contact 215, cap travel) | the bezel or tunnel negative from view-u5's negative fixtures |
| calibration binding / witness | view-u2 view.py + VIEW.md | a perturbed copy of the calibration in this lane |

Feed REA our real inputs: per-frame facts (`<lane>/facts/NNNN.json`, rest-frame.json), the calibrated view module view-u2/view.py, and the lane media or frames. Where an input format does not match, write the conversion in the adapter and record it as a finding.

Deliverables:
- `rea_adapter.py`; `check.sh` (positive exits 0 when every REA verdict matches the table; negative exits 1 on a deliberately mismatched expectation; invalid input exits 2).
- `AGREEMENT.json`: per kind and lane, REA verdict, our verdict, the decisive numbers, and wall time per call (quick level target ≤60 s).
- `FEEDBACK_ROWS.jsonl`: one JSON object per finding (bug, suggestion or question) in the schema of line 1 of /home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/FEEDBACK_REA_REVIEW.jsonl, with from "ViewPoint_3D", the unit id, commit, severity, an exact repro command and input path, expected and actual. Write it only in this lane; the orchestrator appends it to the shared file.
- `RESULT.md` and `MANIFEST.json`.

Constraints: no Blender renders are needed; if you run Blender at all, use -b inside a systemd scope (MemoryHigh 6G, MemoryMax 8G, swap 0) with a 20 GiB MemAvailable floor. Accepted lanes are read-only. Do not modify REA's code; findings go to FEEDBACK_ROWS.jsonl. Every script passes py_compile and an undefined-names scan before use.

## REA pin caveat (16:10, from ViewPoint_REA)
bb02af691e also contains 3 units still under review: RV_CONTACT_MASK_DISTANCE_BRC, RV_EYE_RAY_PIXEL_DISAGREEMENT_BRB, RV_FORWARD_RAY_INTERVAL_BRC. Do not gate check.sh on them. For the u5 contact pair use RV_DECLARED_CONTACT_DISPLACEMENT (accepted). Findings on the three are welcome: set "unit" to their id and note "unaccepted at pin".
