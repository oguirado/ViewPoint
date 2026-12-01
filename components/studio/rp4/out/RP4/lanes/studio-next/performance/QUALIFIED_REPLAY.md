# Qualified assembly replay

The live `studio-next/joint-prototype/MANIFEST.json` records geometry `PASS` for `SN-C-JOINT` and production `WITHHELD`. Bound preflight and run both returned `joint_prototype_hold` with rc **1 [MEASURED]**. `GemDroid-template.blend` was opened for the historical import fixture. Astra qualification and clip calibration are **AUSENTE**. [Wave B result](../joint-prototype/RESULT.md) · [Bound preflight](layout-replay/evidence/closure_live_preflight.json) · [Bound run](layout-replay/evidence/closure_live_run.json) · [Import fixture](layout-replay/evidence/fixture.json)

After Astra qualification, use the orchestrator's digest-pinned binding.

```bash
./replay-qualified.sh preflight "$BINDING_PATH" "$BINDING_SHA256"
./replay-qualified.sh run "$BINDING_PATH" "$BINDING_SHA256"
```

The binding uses `schema: "sn-c-perf.qualified-replay/v1"` and the `path` and `sha256` pins `assembly`, `assembly_metadata`, `joint_positive`, `joint_negative`, `retarget` and `astra_qualification`. Include the published `clay_movie_sha256` and `clay_scene_sha256` map with exact keys `take.blend` and `miss.blend` when sealing the orchestrator binding. Keep the original binding at its canonical path. Admission checks both frozen files against the external pins and `layout-replay/technical.json`. The Blender entry point checks the relevant digest before opening and before sampling. Delivery binds each geometry receipt to the scene it sampled. A changed scene paired with a refreshed local receipt is rejected with the original movie unchanged. [Frozen replay pins](CLAY_REPLAY_PINS.json) · [Admission and delivery controls](layout-replay/evidence/closure_replay_fixture.json)

The joint owner publishes a non-provisional `SN-C-JOINT` manifest with geometry, full template qualification and production all set to `PASS`. The hook uses `PASS` as the explicit production admission value. The manifest inventory binds `GemDroid-template.blend`, `ASSEMBLY.json` and `evidence/CANDIDATE_PIN.json` to the candidate. Its command receipts bind both check modes. The negative receipt identifies the same candidate and records the eccentric pivot, severed wrist, tipped sole, hollow wrist, damaged fork, moved stop and left and right shoulder and hip detachments, with each expected rejection observed.

Astra's attestation lives in `studio-next/astra-verdicts/` and binds `SN-C-JOINT`, `verdict: "PASS"`, `candidate_sha256`, `triangles`, `gate_rcs: {"positive": 0, "negative": 1}` and `negative_sha256`. The import checks the attested triangle count against the opened assembly and enforces **32,000 triangles [TARGET]**.

The retarget file uses `schema: "sn-c-perf.retarget/v1"`, both movie and assembly digests, the `armature` object name, `support_proxy_bone`, and `glove` with its mesh `object` and `contact_point_local`. The `bones` object maps each armature bone to a frozen clay transform object named by `driver` and a rigid **4 × 4 [TARGET]** `driver_to_bone` matrix. The clip-specific retarget file is **AUSENTE**.

The hook imports the pinned production `E2E-SET` and keeps the fixed camera and frozen hand timing. It validates the rigid followers and declared sole suspension, then keys the cap and CRT from measured glove contact. The two rendered movies use the same prop logic. Visibility is checked separately with cap-only camera rays and projected movement. The covered-cap control must fail while preserving physical contact and CRT timing. The technical receipt requires both movies, the crop, both scenes and all geometry receipts under `qualified-replay/`, and binds them to its `binding.json`.

After the technical gate passes, run `./run-panel.sh qualified-replay` at depth **0 [TARGET]**. Bind a fresh stance annotation to the qualified hit with `PERF_STAGE=qualified-replay ./check.sh stance "$ANNOTATION_PATH" "$ANNOTATION_SHA256"`. [Panel handoff](PANEL_HANDOFF.md)
