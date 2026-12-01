# Phase 2 Models and Documentation Report (os-f-w8-p2-01-phase2-models a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `102f5309ff75a7d051f6d97a829ffc33db377594`
- Bound source files read:
  - `docs/design/W8_WORKER_BANK.md`
  - `docs/design/w8d/README.md`
  - `docs/design/w8d/W8_AMENDMENTS.md`
  - `docs/design/w8d/synth/S3_FOLDIN.md`
  - `contracts/worker/os.cu.worker-task.v1.schema.json`
  - `contracts/worker/tests/test_worker_task_schema.py`
  - `src/w8seat/extract.go`
  - `src/w8seat/policy_test.go`
  - `src/w8seat/patchpolicy/patch.go`

## Evidence answers
- E0 (request_index 0): `f9fe953f92ee2f4977b94be684945c024c58867f2831fbe9eeb4a178b50f350e`
- E1 (request_index 1): `class SchemaSubset:`
- E2 (request_index 2): `func textCheck(name string, b []byte, paths []string) error {`
- E3 (request_index 3): `    "scheduler_lease": {`

## Changes
- `docs/design/w8d/phase2/W8_PHASE2_MODELS.md`: Created documentation for Phase 2 sealed-fix models (JP2-01, JP2-05, JP2-07, JP2-09), detailing Go extractor comparisons with line citations, write paths table, and tagged numbers.
- `contracts/worker/tests/test_w8_phase2_models.py`: Created executable reference models and unittest suite covering JP2-01 extract admission, JP2-05 scheduler lease/transitions, JP2-07 body put/resolve/janitor reaping, JP2-09 runtime check, write paths disjointness, and scan tests over `src/w8wave`.

## Test output observed
- Command: `python3 -B -m unittest discover -s contracts/worker/tests -t .`
- Output: `Ran 86 tests in 1.270s VM. OK (skipped=1)`.
- Command: `python3 -B -m unittest contracts.worker.tests.test_w8_phase2_models`
- Output: `Ran 8 tests in 0.007s VM. OK`.

## Limitations
- None.

## ABSENT
- None.
