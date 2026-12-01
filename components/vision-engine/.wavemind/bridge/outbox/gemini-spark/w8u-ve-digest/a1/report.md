# Builder Report: `w8u-ve-digest` (`a1`)

## Source evidence

Read repository `oguirado/vision-engine` at ref `bridge/integration` (observed head commit `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`, task dispatch `observed_source_commit` `09a782300dfbd02f92a3fc353949d3c1d5a4a1c6`) via the connected GitHub MCP server (`get_file_contents`, `list_commits`, and `get_commit`):

- `.wavemind/bridge/inbox/gemini-spark/w8u-ve-digest/a1/task.md` (git blob SHA `95543225e6dc6be8834fc9fb1eb02e92367f87cf`, commit `9b676689f031b4e3ff2d74fc68717a793cb3c307`)
- `.wavemind/bridge/inbox/gemini-spark/w8u-ve-digest/a1/task.json` (git blob SHA `b275d23b4ccd0ffd74a890e91ebd02e2aa348f2b`, commit `9b676689f031b4e3ff2d74fc68717a793cb3c307`)
- `vadapt/xfb.py` (git blob SHA `b8a92fc11ab27489bcd51447dc96a33c791613c6`, 10,007 bytes, commits `802b3a55af92c48d33a0da9f20a834907c39571f` and `d7f5a17254a59306815ea04a2c1e0595cf0eff88`)
- `tests/test_xfb.py` (git blob SHA `0e5cf2a419b72eff602c8f08d7dd8644f860097f`, commits `802b3a55af92c48d33a0da9f20a834907c39571f` and `b02001606dd827ccfc267482c0d0279abf6e4189`)

Prompt binding line:
`PROMPT-ID w8u-ve-digest a1 ade6b90030382445`

## Evidence answers

- **E0 (`request_index: 0`)**: `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- **E1 (`request_index: 1`)**: `def validate_frame(buf, width=None, height=None):`

## Changes

- `vadapt/w8u_digest.py`: Implemented production owner `w8u-ve-digest` using Python stdlib only and `vadapt.xfb`:
  - Revision-bound `w8u-os-contract` evidence container (`ContractEvidence`, `require_contract_evidence`, `numeric_error_code`) where omitted or unaccepted prerequisites remain `AUSENTE` (`PREPARED` status) with no local defaults.
  - W8U XWD subset wrapper (`validate_w8u_xwd`) checking both byte-order fields, `header_size` and `ncolors` bounds, bounded aligned stride, masks, visual class, exact length, and geometry before calling `xfb.validate_frame` and `xfb.rgb24`, with explicit native-to-W8U error translation (`translate_native_xwd_error`).
  - Canonical top-down RGB24 extraction and SHA-256 hashing (`canonical_rgb24_bytes`, `rgb24_sha256_raw`, `rgb24_sha256_hex`) and raw RGB24 buffer validation (`validate_raw_rgb24_buffer`) refusing BGRX mislabelled as RGB24, wrong stride, wrong orientation, wrong format, or missing binding.
  - Separately named optional RGBA8 engine comparison (`rgba8_from_rgb24`, `rgba8_from_xwd`, `compare_rgba8_engine_buffer`) isolated from canonical RGB24 wire digests.
  - Synthetic little-endian BGRX (`build_bgrx_xwd`) and big-endian XRGB (`build_xrgb_xwd`) XWD builders in RAM with distinct headers, colormap entries, and row padding producing identical RGB24 pixels.
  - Big-endian 128-byte `W8UF` frame header/record parser and validator (`parse_w8uf_header`, `build_w8uf_record`, `validate_w8uf_record`) enforcing `min(negotiated_max_record_bytes, geometry_cap)` before body allocation, contiguous `seq` starting at 1, `pair_under_grab` and `tick_valid` flags, double-read XWD A/B canonical RGB24 comparison (`E_TORN`), and advertised `sha256_rgb24` verification (`E_HASH`).
  - Closed 19-key binding validation (`validate_binding`) and sorted compact integer-only UTF-8 canonical JSON serialization (`canonical_json_bytes`) enforcing `/dev/shm/vqa-ramws` root and confined `/dev/shm/vqa-ramws/opensuperficies/os-cu-0/run` child (`E_ROOT`), independent grant authentication (`E_BINDING`), and RAM/frame capacity checks (`E_RAM_QUOTA`, `E_CREDIT`).
  - Closed 10-key frame metadata validation, canonicalization, and hashing (`validate_frame_metadata`, `canonicalize_frame_metadata`, `hash_frame_metadata_raw`, `hash_frame_metadata_hex`) preserving committed tick `0` (`tick=0, tick_valid=True`) vs unavailable tick (`tick=None, tick_valid=False`) and rejecting floats, bool/int tricks, unknown keys, pixel bytes, base64, data URLs, and deltas.
  - Hash-domain separation (`domain_sha256_raw`, `domain_sha256_hex`) across `rgb24`, `ui`/`frame_metadata`, `simulation`, and `binding` domains.
  - U5 `w8u.receipt/v1` vision metadata projection (`project_u5_vision_receipt`) keeping uninjected foreign `action`/`t2`/`state` receipts `None` (never `0`), distinguishing `admitted_actions` from `applied_actions`, enforcing `metadata_only` pixel-replay prohibition after purge, and asserting capture grants no input authority.
  - Control frame validation (`parse_control_frame` for `W8UC` HELLO/ACK/STOP, `W8UH` confirmation, `W8UE` END) and credit window controller (`CreditWindowController`).
- `tests/test_w8u_ve_digest_unit.py`: Added unit test suite with `MANDATORY_CASES` manifest covering all positive and rejecting predicates, independent literal RGB24 byte string + `hashlib.sha256` golden verification, synthetic BGRX/XRGB XWD parity, must-FAIL BGRX-as-RGB24 and wrong-stride fixtures, oversized header and invalid `bitmap_bit_order` vectors, W8UF pre-allocation cap enforcement, tick mode semantics, metadata canonicalization exclusions, U5 receipt projection, hash-domain separation, and credit window state transitions.
- `.wavemind/bridge/outbox/gemini-spark/w8u-ve-digest/a1/report.md`: Recorded source evidence, evidence answers, changes, VM test output, limitations, and `ABSENT` items.
- `.wavemind/bridge/outbox/gemini-spark/w8u-ve-digest/a1/result.json`: Recorded single-line `bridge-result-v1` JSON deliverable.

## Test output observed

Command executed from repo root in the VM (timings labeled **VM**):

```text
$ python3 -m unittest tests.test_w8u_ve_digest_unit && python3 -c 'import importlib,unittest; m=importlib.import_module('"'"'tests.test_w8u_ve_digest_unit'"'"'); s=unittest.defaultTestLoader.loadTestsFromModule(m); flatten=lambda x: [z for y in x for z in flatten(y)] if isinstance(x,unittest.TestSuite) else [x]; ids=[x.id() for x in flatten(s)]; required=getattr(m,'"'"'MANDATORY_CASES'"'"',None); assert isinstance(required,(list,tuple)) and required and all(isinstance(x,str) for x in required) and len(set(required))==len(required) and set(required).issubset(ids), '"'"'missing mandatory behavior manifest or cases'"'"'; r=unittest.TextTestRunner(verbosity=2).run(s); raise SystemExit(0 if r.testsRun and r.wasSuccessful() and not r.skipped and not r.expectedFailures and not r.unexpectedSuccesses else 1)'
...........
----------------------------------------------------------------------
Ran 11 tests in 0.009s (VM)

OK
test_binding_validation_root_confinement_grant_auth_and_quota (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_binding_validation_root_confinement_grant_auth_and_quota) ... ok
test_contract_gate_requires_accepted_revision_bound_evidence_and_no_local_defaults (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_contract_gate_requires_accepted_revision_bound_evidence_and_no_local_defaults) ... ok
test_controls_and_credit_window_single_capacity_exhaustion_duplicate_ack_inflation_and_stop (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_controls_and_credit_window_single_capacity_exhaustion_duplicate_ack_inflation_and_stop) ... ok
test_independent_rgb24_golden_and_synthetic_bgrx_xrgb_equivalence (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_independent_rgb24_golden_and_synthetic_bgrx_xrgb_equivalence) ... ok
test_metadata_canonicalization_rejects_float_bool_tricks_unknown_keys_and_pixel_leaks (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_metadata_canonicalization_rejects_float_bool_tricks_unknown_keys_and_pixel_leaks) ... ok
test_optional_rgba8_engine_comparison_is_separate_from_rgb24_digest (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_optional_rgba8_engine_comparison_is_separate_from_rgb24_digest) ... ok
test_row_must_fail_bgrx_mislabelled_rgb24_and_wrong_stride (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_row_must_fail_bgrx_mislabelled_rgb24_and_wrong_stride) ... ok
test_tick_semantics_committed_zero_vs_unavailable_null (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_tick_semantics_committed_zero_vs_unavailable_null) ... ok
test_u5_receipt_fields_and_hash_domain_separation (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_u5_receipt_fields_and_hash_domain_separation) ... ok
test_w8uf_record_validation_cap_before_allocation_and_double_read_comparison (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_w8uf_record_validation_cap_before_allocation_and_double_read_comparison) ... ok
test_xwd_wrapper_rejects_oversized_header_invalid_bit_order_masks_stride_and_length (tests.test_w8u_ve_digest_unit.TestW8UVeDigestUnit.test_xwd_wrapper_rejects_oversized_header_invalid_bit_order_masks_stride_and_length) ... ok

----------------------------------------------------------------------
Ran 11 tests in 0.022s (VM)

OK
```

## Limitations

- All test timings above (`0.009s` and `0.022s`) were measured inside the builder VM (`VM`); host-level conductor metrics require conductor reruns.
- Execution wave 1 imports no unmerged W8U sibling modules; foreign contract evidence (`w8u-os-contract`) and foreign receipt owners (`action`, `T2`, `STATE`) are injected structurally.

## ABSENT

- Accepted merged `w8u-os-contract` artifact on `bridge/integration` (`AUSENTE` at `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`; contract-governed entry points refuse uninjected/pending evidence with `AUSENTE` and no local defaults).
- Host conductor timing metrics (`ABSENT`; only VM timings were observed).
