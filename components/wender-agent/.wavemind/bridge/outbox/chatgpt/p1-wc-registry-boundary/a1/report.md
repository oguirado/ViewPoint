# Registry boundary a1

## Source evidence
Read task.md, task.json, and wender/perceive/session_registry.py
at ref bridge/integration. Observed head: 9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7.

## Evidence answers
E0 SHA-256: b3d14c813d5c7d1fc282050be99ab348b9746101ae38e0011949c2793bd6e26d
E1 line 25: class RegistryError(ValueError):

## Changes
Registry: add get and canonical_resource, refuse active transport changes.
Tests: 11 focused offline identity/refusal/RGB24 cases.
Docs: interface and line references. Outbox: this report and result.json.

## Test output observed
VM local strict-registry reconstruction: 11 tests, OK.
GitHub Actions bridge-gate run 39585653822, checkout pull/255/merge:
python3 -m unittest tests.test_p1_wc_registry_boundary_unit
Ran 11 tests in 0.074s; OK; job success.
Valid semantic mutants 4/4 killed; survivors 0, equivalents 0,
invalid controls 0, missing anchors 0.

## Limitations
Local full clone unavailable; CI full PR merge checkout passed.
Earlier registry test assumes different transport may share the
capsule/screen alias; owner must reconcile with strict task.
Draft PR, not merged or acceptance-certified.

## ABSENT
Local full-checkout VM gate, broad integration and host performance,
live UI/capsule, network quota: AUSENTE. Four 640x360 windows and
50ms/8ms/1ms/100ms host budgets are TARGET, not measurements.
