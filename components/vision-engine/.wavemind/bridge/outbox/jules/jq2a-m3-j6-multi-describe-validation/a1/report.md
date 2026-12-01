# Task jq2a-m3-j6-multi-describe-validation Attempt a1 Report

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `e7bc08675995c29a68ef8b5e05eb893cf534a057`
- Read evidence: `PROMPT-ID jq2a-m3-j6-multi-describe-validation a1 3327b34baf4e1e8b; cloned e7bc08675995c29a68ef8b5e05eb893cf534a057 at ref bridge/integration`

## Evidence answers
- Request 0 (SHA-256 of `visioncore/parallel.py`): `56e9e2b281d4aa208b80b18d7d979da6cae049628f099bf7ab9553c4fa25a4c2`
- Request 1 (Line 1 of `visioncore/parallel.py`): `# @module {"id":"vc.parallel","layer":4,"stage":"L4","owner":"ARCH","deps":["vc.errors","vc.s1","vc.topology"],"inputs":"frames,grid,workers,cpus","outputs":"TILE_DTYPE[count,N]","invariants":["integer-only","deterministic","byte-identical-to-serial"],"anti_uses":["per-engine branches","clock"],"oracle":"tests/test_parallel.py","book":"HB-VC-a0-arch"}`

## Changes
- `tests/test_jq2a_m3_j6_vadapt_multi_describe_batch_and_validation.py`: Created test module for Gate G M3 1 / INV M3 1. Implemented canonical frozen record dataclasses in the required order, owner symbol probing (`vadapt.multi_describe.describe_windows`), individually scoped `@unittest.expectedFailure` decorator (`@owner_required`) applied only while owner is absent, positive controls, negative mutant contract harness tests, and owner conformance tests (pre-dispatch validation for DPR and contiguous uint8 RGB arrays, order preservation under reversed runner execution, per-item error isolation without retrying completed work).

## Test output observed
```
...xxxx
----------------------------------------------------------------------
Ran 7 tests in 0.002s

OK (expected failures=4)
```

## Limitations
None.

## ABSENT
None.
