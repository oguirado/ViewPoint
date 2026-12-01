# Report: vqa-f-schema-records-tool (a1)

## Source evidence
- Requested ref: `bridge/integration`
- Cloned commit: `39e5427d60e86aa86a58fcb3f373e7e027f72ccb` (`bridge: integration picks up rt (V2EVAL harness)`)
- Bound sources read:
  - `visioncore/schemas/vqa.gop.v1.schema.json`
  - `visioncore/schemas/vqa.tile.v1.schema.json`
  - `visioncore/schemas/vmem.unit.v1.schema.json`
  - `visioncore/canon.py`

## Evidence answers
- E0: `555ecb9e9294a1215db5753c027f131781f9c1021f9bf453e909149a454d6f80`
- E1: `{"$id":"vqa.gop/v1","$schema":"https://json-schema.org/draft/2020-12/schema","additionalProperties":true,"description":"carrier: gops.jsonl row; frame_ids is the exact ordered captured render timeline","properties":{"f0":{"type":"integer"},"f1":{"type":"integer"},"frame_ids":{"items":{"maximum":4294967295,"minimum":0,"type":"integer"},"minItems":1,"type":"array","uniqueItems":true},"gop":{"type":"integer"},"gop_blob_sha256":{"pattern":"^[0-9a-f]{64}$","type":"string"},"gop_canon_sha256":{"pattern":"^[0-9a-f]{64}$","type":"string"},"grid":{"type":"string"},"n_frames":{"minimum":1,"type":"integer"},"schema":{"const":"vqa.gop/v1"}},"required":["schema","gop","grid","f0","f1"],"title":"vqa.gop/v1","type":"object"}`

## Changes
- `tools/check_schema_records.py`: Created stdlib-only CLI record validator that validates JSON/JSONL records against `visioncore/schemas/*.schema.json`, enforces keyword whitelist and `$id` filename mapping, and outputs canonical JSON summaries with exit code 0 (pass) or 2 (fail).
- `tests/test_check_schema_records.py`: Added 16 unit test cases covering schema loading, GOP record validation, mutated row exact path reporting, keyword validation rules, and CLI exit behavior.
- `.wavemind/bridge/outbox/jules/vqa-f-schema-records-tool/a1/result.json`: Bridge result payload.
- `.wavemind/bridge/outbox/jules/vqa-f-schema-records-tool/a1/report.md`: Deliverable report detailing evidence and test output.

## Test output observed
- `python3 -m unittest tests.test_check_schema_records`
  - Exit code: `0`
  - Result: Ran 16 tests in 0.143s - OK
- `python3 -m unittest tests.test_gop`
  - Exit code: `0`
  - Result: Ran 36 tests in 0.434s - OK

## Limitations
- None.

## ABSENT
- None.
