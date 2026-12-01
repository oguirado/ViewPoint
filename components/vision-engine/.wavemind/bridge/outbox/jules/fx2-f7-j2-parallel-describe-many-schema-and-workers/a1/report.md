# Task Report: fx2-f7-j2-parallel-describe-many-schema-and-workers / attempt a1

## Source evidence
Read source files from repository `oguirado/vision-engine` at ref `bridge/integration` (commit `f4cf3965493a052afbb7b704f94e531c98b84d30`):
- `visioncore/parallel.py`
- `tests/test_parallel.py`
- `tests/test_parallel_helpers_unit.py`
- `tests/test_jq1_a3_parallel_worker_schema_range.py`
- `docs/spec/DECODE_SPEC.md`

## Evidence answers
- E0 (request_index 0): `56e9e2b281d4aa208b80b18d7d979da6cae049628f099bf7ab9553c4fa25a4c2`
- E1 (request_index 1): `# @module {"id":"vc.parallel","layer":4,"stage":"L4","owner":"ARCH","deps":["vc.errors","vc.s1","vc.topology"],"inputs":"frames,grid,workers,cpus","outputs":"TILE_DTYPE[count,N]","invariants":["integer-only","deterministic","byte-identical-to-serial"],"anti_uses":["per-engine branches","clock"],"oracle":"tests/test_parallel.py","book":"HB-VC-a0-arch"}`

## Changes
- Created `tests/test_fx2_f7_j2_parallel_describe_many_schema_and_workers.py`:
  - Added test suite `TestFx2F7J2ParallelDescribeManySchemaAndWorkers` with nonduplicate `describe_many` contracts for deferred fix `fx2-f7-visioncore-decode-and-parallel-invariants`.
  - Added expected failure methods for float-valued workers (`1.5`, `2.0`), numeric string workers (`"2"`), `None`, and `True` decorated with `@unittest.expectedFailure` and commenting `fx2-f7-visioncore-decode-and-parallel-invariants`.
  - Added expected failure methods for `ndarray`, `list`, and `tuple` sources with wrong-dtype frames after a valid `uint8` prefix asserting `E_VC_FRAME_SCHEMA` before shared-memory allocation or process creation using spies (`SharedMemory` and process context spies), decorated with `@unittest.expectedFailure` and commenting `fx2-f7-visioncore-decode-and-parallel-invariants`.
  - Added input frame snapshots to prove refusal leaves input frames unchanged.
  - Added undecorated passing control tests for wrong channel counts retaining `E_VC_FRAME_SHAPE`.
  - Added undecorated passing four-worker vs serial parity control test with `cpus=[]` and repeated frames spanning partition boundaries, verifying descriptor bytes and all `return_s0` outputs.

## Test output observed
Timing: [VM 0.105s]

Command run:
`python3 -m unittest -v tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers`

Output:
```text
test_control_four_worker_parity_and_return_s0_with_empty_cpus (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... ok
test_control_wrong_channels_1ch_raises_frame_shape (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... ok
test_control_wrong_channels_4ch_raises_frame_shape (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... ok
test_expected_failure_list_wrong_dtype_after_uint8_prefix_refused (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... expected failure
test_expected_failure_ndarray_wrong_dtype_after_uint8_prefix_refused (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... expected failure
test_expected_failure_tuple_wrong_dtype_after_uint8_prefix_refused (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... expected failure
test_expected_failure_workers_float1_5_refused (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... expected failure
test_expected_failure_workers_float2_0_refused (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... expected failure
test_expected_failure_workers_none_refused (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... expected failure
test_expected_failure_workers_numeric_string_refused (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... expected failure
test_expected_failure_workers_true_refused (tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers.TestFx2F7J2ParallelDescribeManySchemaAndWorkers) ... expected failure

----------------------------------------------------------------------
Ran 11 tests in 0.105s

OK (expected failures=8)
```

## Limitations
None. The implementation of `describe_many` parameter range and schema checks is deferred under the factory sealed-path rule.

## ABSENT
Nothing to report.
