# Report for Task jq1-a3-parallel-worker-schema-range (attempt a1)

## Source evidence
Read ref `bridge/integration` at observed commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`.
Nonce: 17c7df7f8f5c66c6.

## Evidence answers
- E0 (request_index 0): `56e9e2b281d4aa208b80b18d7d979da6cae049628f099bf7ab9553c4fa25a4c2`
- E1 (request_index 1): `    frames = source if isinstance(source, (np.ndarray, list, tuple)) else frames_array(source)`

## Changes
- Created `tests/test_jq1_a3_parallel_worker_schema_range.py`: Added adversarial unit tests for `visioncore.parallel.describe_many`.
  - Grid: 64x48.
  - Test frames generated using `numpy.random.default_rng(seed=7)` with shape `(4, 48, 64, 3)` and dtype `uint8`.
  - Separate `@unittest.expectedFailure` test methods for B1 (float32 ndarray and int16 list with `workers=2` and `cpus=[]`) asserting `VqaError` code `E_VC_FRAME_SCHEMA`.
  - Separate `@unittest.expectedFailure` test methods for B2 (`workers=-3` and `workers=False`) asserting `VqaError` code `E_VC_PARAM_RANGE`.
  - Passing negative control using a list of 4-channel uint8 frames (48x64x4) asserting `E_VC_FRAME_SHAPE`.
  - Passing valid uint8 two-worker control with `workers=2` and `cpus=[]`.

## Test output observed
VM execution timing: 0.045s (VM).

```
test_expected_failure_float32_ndarray_workers2_b1 (tests.test_jq1_a3_parallel_worker_schema_range.TestParallelWorkerSchemaRange.test_expected_failure_float32_ndarray_workers2_b1) ... expected failure
test_expected_failure_int16_list_workers2_b1 (tests.test_jq1_a3_parallel_worker_schema_range.TestParallelWorkerSchemaRange.test_expected_failure_int16_list_workers2_b1) ... expected failure
test_expected_failure_workers_false_b2 (tests.test_jq1_a3_parallel_worker_schema_range.TestParallelWorkerSchemaRange.test_expected_failure_workers_false_b2) ... expected failure
test_expected_failure_workers_negative_three_b2 (tests.test_jq1_a3_parallel_worker_schema_range.TestParallelWorkerSchemaRange.test_expected_failure_workers_negative_three_b2) ... expected failure
test_passing_negative_control_four_channel_shape (tests.test_jq1_a3_parallel_worker_schema_range.TestParallelWorkerSchemaRange.test_passing_negative_control_four_channel_shape) ... ok
test_valid_uint8_two_worker_control (tests.test_jq1_a3_parallel_worker_schema_range.TestParallelWorkerSchemaRange.test_valid_uint8_two_worker_control) ... ok

----------------------------------------------------------------------
Ran 6 tests in 0.045s

OK (expected failures=4)
```

## Limitations
None.

## ABSENT
None.
