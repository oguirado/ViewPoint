# Report for task os-f-w8-3-19-jules-massive-manifest attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `53df5672ba3b018db1c9ce5bc29317e5eee94676`
- Source read evidence: `PROMPT-ID os-f-w8-3-19-jules-massive-manifest a1 f41cd9f517396822`

## Evidence answers
- E0 (request_index 0): `f2a2be99493a3fd8a813b7e47ba16a97c2f096d707f58f73bd61eaff7d319eb5` (`docs/design/W8_WORKER_BANK.md`)
- E1 (request_index 1): `d06f796ec978ced4282aa18f73cb382cd0026478144e0d4bb18d724046f11ea7` (`src/w8muse/README.md`)

## Changes
- `tests/w8evidence/julesmanifest/__init__.py`: Created package initialization file for local Jules massive manifest test package.
- `tests/w8evidence/julesmanifest/validator.py`: Implemented Python stdlib validators and carrier models for manifest, capture, transcript, speech payload, sidecar, identity binding, snapshot, loop carrier, and text-only training-signal carrier. Handled exit code conventions (0, 2, 3, 4, 5, 6, 7) and strict forbidden code 1.
- `tests/w8evidence/julesmanifest/test_manifest.py`: Implemented pytest test suite testing positive controls and required must-FAIL scenarios (unmerged dependency, changed suite digest, missing negative control, stale host evidence, unqualified width, copied receipt, hidden failed attempt, missing STOP envelope, inferred live authorization, and socket temporary directory path length constraint).

## Test output observed
```
PYTHONPATH=. python3 -m pytest -q tests/w8evidence/julesmanifest
................                                                         [100%]
16 passed in 0.09s
```

## Limitations
- Unit-level offline task only. No actual massive execution, live orchestration, or container launch was executed as specified by the task objective.

## ABSENT
- None.
