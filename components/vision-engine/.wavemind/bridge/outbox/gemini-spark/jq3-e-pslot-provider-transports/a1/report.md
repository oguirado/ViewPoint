# Report: jq3-e-pslot-provider-transports / attempt a1

## Source evidence
- Repository: `oguirado/vision-engine`
- Requested ref: `bridge/integration`
- Observed commit at `bridge/integration`: `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b` (dispatch commit `11e15046f2f0022a38713499dff9dcd00bc760e6`; task card `observed_source_commit`: `7e05dffcd91d38c3a4f611c5e2992a1aba577695`)
- Read via GitHub MCP (`get_file_contents`, `list_commits`, `get_commit` with `ref="bridge/integration"`):
  - `.wavemind/bridge/inbox/gemini-spark/jq3-e-pslot-provider-transports/a1/task.md` (blob SHA `d2b4420da4fce86bc5e3f173554325ffc0afa91b`)
  - `.wavemind/bridge/inbox/gemini-spark/jq3-e-pslot-provider-transports/a1/task.json` (blob SHA `1b81f5ba32c0cd5ca8edaf9c9cd01f17f5e8e305`)
  - `vadapt/xfb.py` (blob SHA `b8a92fc11ab27489bcd51447dc96a33c791613c6`, 10007 bytes, commits `802b3a55af92c48d33a0da9f20a834907c39571f` and `d7f5a17254a59306815ea04a2c1e0595cf0eff88`)

## Evidence answers
- **E0 (`request_index`: 0)**: `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- **E1 (`request_index`: 1)**: `"""vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).`

## Changes
- `vadapt/pslot_frame_ref.py`: Implemented the immutable exact RAM frame-reference API (`FrameRef`, `RamFrameRef`, `RoiBox`, `FrameProvenance`, `admit_frame`, `admit_xwd_frame`, `validate_roi`, `compute_rgb24_sha256`) and frozen refusal hierarchy (`FrameRefError`, `FrameFormatError`, `FrameGeometryError`, `RoiValidationError`, `RoiBoundsError`, `FrameImmutabilityError` with typed error codes `E_FRAME_NULL`, `E_FRAME_TYPE`, `E_FRAME_DTYPE`, `E_FRAME_CONTIGUOUS`, `E_FRAME_GEOMETRY`, `E_ROI_TYPE`, `E_ROI_EMPTY`, `E_ROI_BOUNDS`, `E_COORD_BOUNDS`, `E_IMMUTABLE`). Copies and write-locks caller C-contiguous `uint8` RGB pixels on admission so post-admission caller mutations cannot alter evidence; enforces container-independent canonical RGB24 SHA-256 digests matching `vadapt.xfb.rgb24` and `vadapt.xfb.frame_sha256`; preserves full-frame (`root_sha256`) and immediate parent (`parent_sha256`) digest provenance and validated coordinate transforms across crop chains.
- `tests/test_jq3_e_pslot_frame_ref.py`: Added focused unit, seeded bounded synthetic property (`seed=20261020`, 64 cases with minimal counterexample shrinker), and barrier-synchronized concurrency tests with thread leak checks covering byte-level digest expectations, container independence, mutation-after-admission isolation, input dtype/contiguity/geometry validation, ROI boundary conditions, and coordinate transforms.
- `.wavemind/bridge/outbox/gemini-spark/jq3-e-pslot-provider-transports/a1/report.md` and `.wavemind/bridge/outbox/gemini-spark/jq3-e-pslot-provider-transports/a1/result.json`: Recorded task evidence, test outputs, and deliverables metadata.

## Test output observed
Gate command executed in local sandbox (`VM`):
```text
$ python3 -m unittest -v tests.test_jq3_e_pslot_frame_ref
test_concurrent_admission_and_cropping_with_barriers_and_leak_check (tests.test_jq3_e_pslot_frame_ref.TestPslotFrameRefContract.test_concurrent_admission_and_cropping_with_barriers_and_leak_check) ... ok
test_container_independent_equal_hashes (tests.test_jq3_e_pslot_frame_ref.TestPslotFrameRefContract.test_container_independent_equal_hashes) ... ok
test_independent_byte_level_digest_expectations (tests.test_jq3_e_pslot_frame_ref.TestPslotFrameRefContract.test_independent_byte_level_digest_expectations) ... ok
test_input_validation_controls_and_single_condition_negatives (tests.test_jq3_e_pslot_frame_ref.TestPslotFrameRefContract.test_input_validation_controls_and_single_condition_negatives) ... ok
test_module_exports_and_scope_boundaries (tests.test_jq3_e_pslot_frame_ref.TestPslotFrameRefContract.test_module_exports_and_scope_boundaries) ... ok
test_mutation_after_admission_does_not_alter_evidence (tests.test_jq3_e_pslot_frame_ref.TestPslotFrameRefContract.test_mutation_after_admission_does_not_alter_evidence) ... ok
test_roi_boundaries_bool_rejection_and_nested_provenance (tests.test_jq3_e_pslot_frame_ref.TestPslotFrameRefContract.test_roi_boundaries_bool_rejection_and_nested_provenance) ... ok
test_seeded_bounded_synthetic_properties_and_minimal_counterexample (tests.test_jq3_e_pslot_frame_ref.TestPslotFrameRefContract.test_seeded_bounded_synthetic_properties_and_minimal_counterexample) ... ok

----------------------------------------------------------------------
Ran 8 tests in 1.263s

OK

$ python3 -m unittest tests.test_jq3_e_pslot_frame_ref
........
----------------------------------------------------------------------
Ran 8 tests in 0.354s

OK
```
- Runtime measurements (`VM`): `1.263s` (verbose run), `0.354s` (standard gate run); 8 tests, 0 skipped, 0 expectedFailure.
- Host hardware measurements: `AUSENTE`.

## Limitations
- Scope is restricted to wave-1 `vadapt/pslot_frame_ref.py` and `tests/test_jq3_e_pslot_frame_ref.py`; provider transport, PNG encoding, and provider registry belong to their respective PSLOT wave modules and are not owned or imported here.
- All test execution timings were measured inside the sandbox `VM`.

## ABSENT
- Planned unmerged PSLOT sibling module exports (provider transport, PNG encoding, cache contract, provider fusion, judge clips): `AUSENTE` until their respective wave-1 producers merge.
- Physical host runtime and hardware telemetry outside the sandbox `VM`: `AUSENTE`.
- Unknown provider capabilities, limits, and tariffs: `AUSENTE`.
