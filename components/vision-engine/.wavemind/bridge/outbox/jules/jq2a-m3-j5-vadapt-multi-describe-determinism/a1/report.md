# Report for task jq2a-m3-j5-vadapt-multi-describe-determinism / attempt a1

## Source evidence
Read source files at ref `bridge/integration` (observed commit `e7bc08675995c29a68ef8b5e05eb893cf534a057`).
Calculated sha256 of `visioncore/parallel.py` and retrieved line 1 verbatim.

## Evidence answers
- E0 (request_index 0): `56e9e2b281d4aa208b80b18d7d979da6cae049628f099bf7ab9553c4fa25a4c2`
- E1 (request_index 1): `# @module {"id":"vc.parallel","layer":4,"stage":"L4","owner":"ARCH","deps":["vc.errors","vc.s1","vc.topology"],"inputs":"frames,grid,workers,cpus","outputs":"TILE_DTYPE[count,N]","invariants":["integer-only","deterministic","byte-identical-to-serial"],"anti_uses":["per-engine branches","clock"],"oracle":"tests/test_parallel.py","book":"HB-VC-a0-arch"}`

## Changes
- `tests/test_jq2a_m3_j5_vadapt_multi_describe_determinism.py`:
  - Created unit test suite implementing gate G M3 5: Independent predecessor histories match serial runs across worker counts (1, 2, 4) and reversing runner completions.
  - Implemented negative mutant test asserting that grouping unrelated frames across target windows as a temporal sequence alters history and descriptors.
  - Added INV-M3-1 input validation tests (contiguous uint8 RGB arrays, positive per-target DPR).
  - Added RAM input ownership, read-only guarantees, and offline mock fixture safety.
  - Added structural validation for canonical frozen dataclasses (`Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`).
  - Wrapped owner-dependent test methods in individually scoped `unittest.expectedFailure` decorators that dynamically unwrap when `vadapt.multi_describe` lands.

## Test output observed
```
.xxxx
----------------------------------------------------------------------
Ran 5 tests in 0.014s

OK (expected failures=4)
```
- `test_canonical_dataclass_field_order_and_structures`: PASSED (ordinary pass verifying proposed dataclass field order)
- `test_gate_g_m3_5_independent_predecessor_histories_match_serial`: EXPECTED FAILURE (owner symbol `vadapt.multi_describe` absent)
- `test_negative_mutant_unrelated_frames_grouped_as_temporal_sequence_fails_isolation`: EXPECTED FAILURE (owner symbol `vadapt.multi_describe` absent)
- `test_inv_m3_1_validation_non_contiguous_or_non_uint8_rgb_and_positive_dpr`: EXPECTED FAILURE (owner symbol `vadapt.multi_describe` absent)
- `test_ram_input_ownership_read_only_and_offline_io_safety`: EXPECTED FAILURE (owner symbol `vadapt.multi_describe` absent)

## Limitations
- Production owner module `vadapt.multi_describe` (owning task `jq2a-m3-c1-multi-describe`) is not yet merged; test cases using `_invoke_describe_windows` correctly evaluate as `expectedFailure`.

## ABSENT
- None.
