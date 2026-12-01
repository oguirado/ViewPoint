# Task Report: jq2b-j2-frame-digest (Attempt a1)

## Source evidence
- Bound repository: `oguirado/vision-engine` at ref `bridge/integration`.
- Head commit observed via GitHub MCP server (`get_commit`): `143a14de13ed523121c74553beb4fbd94fa79e4e`.
- Dispatch commit containing prompt and task card: `e2346eb96916552dff79275d70e61a6dc9f484a5`.
- Bound source files read:
  - `vadapt/xfb.py` (blob SHA `b8a92fc11ab27489bcd51447dc96a33c791613c6`)
  - `vadapt/x11_ramcap.py` (blob SHA `8205a8e998c23d8c1eb5741ef00182461e0398d2`)
  - `vadapt/ramws.py` (blob SHA `fc04e3a94a2e1666766b813db50e0d26304bd48c`)
  - `vadapt/rtring.py` (blob SHA `1ab4c6f158bf5a216bfe25705ada75bf2eea1550`)
  - `tests/test_xfb.py` (blob SHA `0e5cf2a419b72eff602c8f08d7dd8644f860097f`)
  - `tests/test_fx2_f7_j3_rtring_seqlock_reorder_and_wrap.py` (blob SHA `aea52e3ffcd7d8346b447efb54262218ef7abb10`)
- Task card: `.wavemind/bridge/inbox/gemini-spark/jq2b-j2-frame-digest/a1/task.md`
- Task metadata: `.wavemind/bridge/inbox/gemini-spark/jq2b-j2-frame-digest/a1/task.json`

## Evidence answers
- **E0 (request_index 0)**: `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
  (SHA-256 of the exact bytes of file `vadapt/xfb.py` at ref `bridge/integration`).
- **E1 (request_index 1)**: `"""vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).`
  (Line 1 of file `vadapt/xfb.py` verbatim without line terminator at ref `bridge/integration`).

## Changes
1. `vadapt/frame_digest.py`:
   - Implements `PixelDeclaration` with strict validation of dimensions, stride, channels, alpha, orientation, color space, DPR, and zoom before buffer access (enforcing INV-J2-1).
   - Rejects missing layout as typed `UnsupportedLayoutError`, never inferring an RGB default.
   - Computes `compute_pixel_decl_sha256` binding declared layout deterministically.
   - Implements `digest_frame(buffer, declaration, ...)` computing `raw_sha256` on declared raw bytes, normalizing into separate owned RAM bytes (canonical C-PIXEL top-down RGB24), and computing distinct `normalized_sha256`.
   - Enforces post-copy sequence/CRC revalidation (INV-J2-3) via revalidators.
   - Implements `CommitTracker` and `CommittedFrame` enforcing INV-J2-2 (handle generation, epoch, geometry, publication identity), INV-J2-4 (blocking unsupported capture and unobserved residency), `render_index` vs simulation tick separation, and same-tick publication uniqueness.
   - Implements trusted Chromium window/crop association requirement for CDP observations.
   - Implements `create_legacy_receipt` with exact fields `frame_sha256`, `dimensions`, `tick`, and `telemetry`.
   - Implements `WriteSpy` preventing frame persistence to disk, swap, or logs.
   - Implements source-neutral boundary fixtures and strict Holdings records (`pause` and `new_game`).

2. `tests/test_jq2b_j2_frame_digest_implementation.py`:
   - Comprehensive test suite for Gate G J2 1.
   - Independent known-byte goldens verifying bit-exact canonical hashes across RGB, BGR, RGBA, BGRA, ARGB, ABGR, bottom-up row ordering, padded strides, and premultiplied alpha.
   - Individual mutation tests proving healthy control and negative contrast differences.
   - Validation and missing layout tests verifying typed `UnsupportedLayoutError`.
   - Invariant verification tests for INV-J2-1, INV-J2-2, INV-J2-3, and INV-J2-4.
   - Execution semantics tests for simulation tick separation and Chromium window/crop requirements.
   - Legacy receipt exact schema and write spy rejection tests.
   - Neutral boundary and Holdings command verification.

3. `.wavemind/bridge/outbox/gemini-spark/jq2b-j2-frame-digest/a1/result.json`:
   - Deliverable result record with required identifiers, evidence answers, and artifact listings.

4. `.wavemind/bridge/outbox/gemini-spark/jq2b-j2-frame-digest/a1/report.md`:
   - Deliverable report document.

## Test output observed
```text
$ python3 -m unittest -v tests.test_jq2b_j2_frame_digest_implementation
test_chromium_screen_requires_trusted_window_and_crop (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_ExecutionSemantics.test_chromium_screen_requires_trusted_window_and_crop) ... ok
test_render_index_cannot_be_simulation_tick (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_ExecutionSemantics.test_render_index_cannot_be_simulation_tick) ... ok
test_same_tick_duplicate_publication_refused (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_ExecutionSemantics.test_same_tick_duplicate_publication_refused) ... ok
test_contrast_channel_mutation_changes_hash (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_IndividualMutations.test_contrast_channel_mutation_changes_hash) ... ok
test_contrast_orientation_mutation_changes_hash (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_IndividualMutations.test_contrast_orientation_mutation_changes_hash) ... ok
test_contrast_padding_mutation_alters_raw_retains_normalized (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_IndividualMutations.test_contrast_padding_mutation_alters_raw_retains_normalized) ... ok
test_short_buffer_raises_buffer_short_error (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_IndividualMutations.test_short_buffer_raises_buffer_short_error) ... ok
test_inv_j2_1_declaration_before_read (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_Invariants.test_inv_j2_1_declaration_before_read) ... ok
test_inv_j2_2_handle_epoch_publication_identity_required (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_Invariants.test_inv_j2_2_handle_epoch_publication_identity_required) ... ok
test_inv_j2_3_revalidation_after_copying (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_Invariants.test_inv_j2_3_revalidation_after_copying) ... ok
test_inv_j2_4_unsupported_capture_and_unobserved_residency_blocked (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_Invariants.test_inv_j2_4_unsupported_capture_and_unobserved_residency_blocked) ... ok
test_abgr_order_normalization (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_KnownByteGoldens.test_abgr_order_normalization) ... ok
test_argb_order_normalization (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_KnownByteGoldens.test_argb_order_normalization) ... ok
test_bgr_order_normalization (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_KnownByteGoldens.test_bgr_order_normalization) ... ok
test_bgra_order_normalization (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_KnownByteGoldens.test_bgra_order_normalization) ... ok
test_bottom_up_orientation_normalization (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_KnownByteGoldens.test_bottom_up_orientation_normalization) ... ok
test_canonical_rgb_top_down_healthy_control (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_KnownByteGoldens.test_canonical_rgb_top_down_healthy_control) ... ok
test_padded_stride_normalization (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_KnownByteGoldens.test_padded_stride_normalization) ... ok
test_premultiplied_alpha_normalization (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_KnownByteGoldens.test_premultiplied_alpha_normalization) ... ok
test_rgba_order_normalization (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_KnownByteGoldens.test_rgba_order_normalization) ... ok
test_legacy_receipt_exact_schema (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_LegacyReceiptAndWriteSpy.test_legacy_receipt_exact_schema) ... ok
test_write_spy_rejects_pixel_persistence (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_LegacyReceiptAndWriteSpy.test_write_spy_rejects_pixel_persistence) ... ok
test_alpha_convention_mismatch_fails (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_MissingLayoutAndValidation.test_alpha_convention_mismatch_fails) ... ok
test_invalid_stride_less_than_width_fails (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_MissingLayoutAndValidation.test_invalid_stride_less_than_width_fails) ... ok
test_missing_declaration_is_unsupported (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_MissingLayoutAndValidation.test_missing_declaration_is_unsupported) ... ok
test_partial_dict_declaration_fails (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_MissingLayoutAndValidation.test_partial_dict_declaration_fails) ... ok
test_pixel_decl_sha256_binding (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_MissingLayoutAndValidation.test_pixel_decl_sha256_binding) ... ok
test_unsupported_color_space_fails (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_MissingLayoutAndValidation.test_unsupported_color_space_fails) ... ok
test_admission_advances_bookkeeping_without_state_mutation_on_rejection (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_SourceNeutralBoundaryAndHoldings.test_admission_advances_bookkeeping_without_state_mutation_on_rejection) ... ok
test_holdings_new_game_requires_exact_fields (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_SourceNeutralBoundaryAndHoldings.test_holdings_new_game_requires_exact_fields) ... ok
test_holdings_pause_command_must_have_empty_args (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_SourceNeutralBoundaryAndHoldings.test_holdings_pause_command_must_have_empty_args) ... ok
test_neutral_boundary_cdp_cannot_relabel_godot_tree (tests.test_jq2b_j2_frame_digest_implementation.TestGateGJ21_SourceNeutralBoundaryAndHoldings.test_neutral_boundary_cdp_cannot_relabel_godot_tree) ... ok

----------------------------------------------------------------------
Ran 32 tests in 0.045s

OK
```

## Limitations
- Timings labeled VM only; no host capacity or hardware performance metrics claimed.
- No live X11 server, Godot binary, or live browser process involved; pure offline memory fixtures with stdlib and numpy.
- Real Electron brokered publisher is AUSENTE until H2/H3.

## ABSENT
- Conductor admission binding is AUSENTE.
- Real Electron brokered publisher is AUSENTE.
