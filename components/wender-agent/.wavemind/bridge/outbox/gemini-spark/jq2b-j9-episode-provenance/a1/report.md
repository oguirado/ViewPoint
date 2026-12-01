# Builder Report: `jq2b-j9-episode-provenance` (Attempt `a1`)

## Source evidence

All bound files and inbox task definitions were read from repository `oguirado/wender-agent` at ref `bridge/integration` via the connected `gemini-spark-mcp` GitHub MCP server:

- **Ref requested**: `bridge/integration`
- **Observed HEAD commit on `bridge/integration`**: `91bfb5106dc60b4c19bc70ddffb127e4f5900d4c`
- **Observed source commit (`task.json`)**: `1342a535f6fcdb34df781ed83aec993cf429e1b7`
- **Task dispatch commit**: `7fdb7eb40f172d18a2b4311950c52eda349275df`
- **Task card and metadata read**:
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j9-episode-provenance/a1/task.md`
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j9-episode-provenance/a1/task.json`
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j9-episode-provenance/a1/PROMPT.md`
- **Bound source files read at `bridge/integration`**:
  - `wender/learn/replay.py` (git blob SHA: `36b447834e005085e6834d8ef8cfb9921633519c`, commit `0e6958ec859d82ed89167e446841cc1331d07832`, SHA-256: `8989657117a5bef4388d348f22383a449755a2aa251fba7c67c8b692875bf8ac`, 227 lines)
  - `wender/learn/segmenter.py` (commit `9470dccd437359bc97198ccbe8dd2f64ed9cd341`)
  - `wender/remember/skills.py`
  - `wender/remember/store.py`
  - `wender/remember/program_map.py`
  - `tests/test_skill_replay.py`
  - `tests/test_segmenter.py`

## Evidence answers

- **E0 (request_index 0)**: `8989657117a5bef4388d348f22383a449755a2aa251fba7c67c8b692875bf8ac`
- **E1 (request_index 1)**: `def _match_node(node, predicate):`

## Changes

1. **`wender/remember/episode_provenance.py`**:
   - Implemented exclusive production owner for `jq2b-j9-episode-provenance` following INV J9 1 through INV J9 4.
   - Defined canonical frozen dataclasses: `EpisodeManifest`, `ProvenanceRecord`, `HoldoutIdentity`, `EpisodeOutcome`, and `BoundProvenanceSkill`.
   - Defined `PROVENANCE_FIELDS`: `episode_manifest_sha256`, `trace_sha256`, `initial_checkpoint_sha256`, `build_id`, `content_id`, `schema_id`, `source_kind`, `replay_mode`, `support_path`, `verification_ref`, and `evidence_version`.
   - Defined `REPLAY_MODES` (`core`, `grounding`, `branch`), distinguishing trusted core reexecution, recorded-observation grounding, and supported recorded-branch traversal.
   - Implemented `bind_provenance` returning an immutable outer provenance wrapper (`BoundProvenanceSkill`) preserving existing inner skill schema without modification.
   - Implemented `evaluate_gate_g_j9_1` enforcing Acceptance Gate G-J9-1 (exact provenance and holdout identity; negative contrast rejecting foreign build despite identical seed; positive control matching pinned manifest and checkpoint).
   - Enforced INV J9 3: economic success disallows proposals, refusals, accepted navigation, and unverified terminals; missing frames fail loudly as `AusenteError` rather than fabricating screenshots.
   - Implemented `promote_skill` requiring public replay and skill admission (`skills.admit`) plus exact provenance.
   - Implemented `EpisodeProvenanceIndex`: transactional outer index serializing by episode manifest, skill, and evidence version, refusing stale completion and conflicting support atomically.
   - Implemented `WriteSpy` rejecting pixel and receipt leakage.

2. **`tests/test_jq2b_j9_episode_provenance_implementation.py`**:
   - Implemented substantive public-path unit tests exercising real public APIs of `episode_provenance`.
   - Tested healthy control binding, all 11 provenance fields, and skill schema preservation.
   - Tested Gate G-J9-1 positive control and negative contrast with same seed and foreign build.
   - Tested rejection of altered content, schema, source, trace, and checkpoint.
   - Tested replay modes (`core`, `grounding`, `branch`) and unexecuted branch support semantics.
   - Tested INV J9 3 economic success constraints and AUSENTE missing frame handling.
   - Tested `promote_skill` prerequisites and holdout gate enforcement.
   - Tested atomic transactional storage in `EpisodeProvenanceIndex` with stale completion and conflicting support refusals.
   - Tested `WriteSpy` pixel frame and base64 leakage detection.
   - Tested both source policies (Holdings policy with pause command and Web/Browser policy) without cross-labeling.

3. **Deliverables**:
   - `.wavemind/bridge/outbox/gemini-spark/jq2b-j9-episode-provenance/a1/result.json`: Single-line canonical bridge result.
   - `.wavemind/bridge/outbox/gemini-spark/jq2b-j9-episode-provenance/a1/report.md`: Builder execution report.

## Test output observed

1. Acceptance gate suite:
   ```text
   $ python3 -m unittest tests.test_jq2b_j9_episode_provenance_implementation
   ............
   ----------------------------------------------------------------------
   Ran 12 tests in 0.013s [VM]

   OK
   ```

2. Offline bound regression suites:
   ```text
   $ python3 -m unittest tests.test_jq2b_j9_episode_provenance_implementation tests.test_skill_replay tests.test_segmenter
   ........................
   ----------------------------------------------------------------------
   Ran 24 tests in 0.084s [VM]

   OK
   ```

3. Repository tool checks:
   - `python3 tools/layer_check.py`: passed with 0 violations.
   - `python3 tools/anchors.py --q episode_provenance`: confirmed anchors registered.

## Limitations

- Offline testing only: no X server, Godot binary, live browser, or network was launched per offline constraints.
- Frame buffers and opaque checkpoint bytes remain volatile in RAM; only approved bounded metadata is indexed.

## ABSENT

None. All bound files, evidence requests (E0, E1), and required provenance interfaces were established directly from `oguirado/wender-agent` at ref `bridge/integration`.
