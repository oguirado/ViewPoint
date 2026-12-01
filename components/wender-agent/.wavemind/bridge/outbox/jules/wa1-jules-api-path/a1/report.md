## Source evidence
- PROMPT-ID line: PROMPT-ID wa1-jules-api-path a1 40912aa674524255
- Nonce: 40912aa674524255
- Requested ref: `bridge/integration`
- Observed commit: `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9` (read via `git log -n 1`)

## Evidence answers
- E0 (request_index 0): `Paths, most structured first: app API/MCP (e.g. Blender bpy) -> AX/DOM action -> coordinates.`
- E1 (request_index 1): `PATHS = ("api", "ax", "coordinates")  # order = preference`

## Changes
- `wender/act/api_path.py`: Created module `wa.act.api_path` (Layer 1, owner ACT, deps `wa.state.schema`, book `HB-WA-s2-act`). Implemented `ApiRefused`, `ApiCallSpec`, `AppApiAdapter`, `BpyExampleAdapter`, `FakeApiAdapter`, and `run_api_action`. Added `@module` header and `@anchor` comments for all public symbols.
- `tests/test_api_path.py`: Created unit tests testing allowlist enforcement, float parameter refusal, irreversible call refusal without confirmation, byte-stable snippet rendering, injection attempt refusal, and `FakeApiAdapter` call recording.
- `.wavemind/bridge/outbox/jules/wa1-jules-api-path/a1/result.json`: Bridge result metadata.
- `.wavemind/bridge/outbox/jules/wa1-jules-api-path/a1/report.md`: Task execution report.

## Test output observed
```
python3 -m unittest tests.test_api_path tests.test_layers tests.test_repo_conventions
......................
----------------------------------------------------------------------
Ran 22 tests in 2.656s

OK
```

## Limitations
None. All required features and tests passed cleanly.

## ABSENT
Nothing absent.
