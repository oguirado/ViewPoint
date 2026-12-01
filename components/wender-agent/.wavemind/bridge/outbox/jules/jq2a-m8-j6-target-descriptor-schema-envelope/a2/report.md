# Task Report: jq2a-m8-j6-target-descriptor-schema-envelope (attempt a2)

## Source evidence
- Read repository `oguirado/wender-agent` at ref `bridge/integration`, commit `8a96b1c1e6f65915c2a4b3f1e2c5d75051f1c944`.
- Bound source files inspected: `wender/state/schema.py`, `wender/perceive/session_registry.py`, task specification `.wavemind/bridge/inbox/jules/jq2a-m8-j6-target-descriptor-schema-envelope/a2/task.md`.

## Evidence answers
- **E0 (request_index 0)**: `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b` (SHA-256 of `wender/state/schema.py` at ref `bridge/integration`).
- **E1 (request_index 1)**: `        rgb: object` (Line 93 of `wender/state/schema.py` without line terminator).

## Changes
- Created `tests/test_jq2a_m8_j6_target_descriptor_schema_envelope.py`:
  - Contains full test suite implementing Gate G M8 6 for `build_target_descriptor` and `validate_target_descriptor`.
  - Probes owner symbols in `wender.state.schema` via conditional probing decorator `expected_failure_if_absent`.
  - Imports shared records from `wender.perceive.session_registry` with frozen fallback dataclasses conforming to the exact field order specification.
  - Tests positive controls (valid descriptor building and validation), rejection of leaked descriptor keys into base `TOP_KEYS`, rejection of float values and keys, rejection of negative epochs/frame sequences, nonpositive DPR, stale caller-registry epochs, malformed handles, and invalid nested base state.
  - Tests negative mutants ensuring descriptor keys merged into inner state or skipped nested validation fail.

## Test output observed
```
python3 -m unittest tests.test_jq2a_m8_j6_target_descriptor_schema_envelope
...........
----------------------------------------------------------------------
Ran 11 tests in 0.032s

OK
```

## Limitations
None. All 11 unit tests executed and passed cleanly in the local environment.

## ABSENT
Nothing absent.
