# Report: jq2b-j4-episode-spec / attempt a1

## Source evidence
- PROMPT-ID line: `PROMPT-ID jq2b-j4-episode-spec a1 13bcd40f95206729`
- Repository: `oguirado/wender-agent`
- Requested ref: `bridge/integration`
- Observed source commit: `dfd61136ba985c1a1be1ca77f2dd06299587cacf` (branch head at dispatch read: `8a96b1c1e6f65915c2a4b3f1e2c5d75051f1c944`, task dispatch commit: `0ff96cbfef01c64c0c0e15b3101fc3a396232d38`)
- Read via GitHub MCP (`get_file_contents`, `list_commits`, and `get_commit` at ref `bridge/integration`):
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j4-episode-spec/a1/task.md` (blob SHA `2e722bb81911e2e8f51e903a4286c8710bb703c4`)
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j4-episode-spec/a1/task.json` (blob SHA `72321ed2777cb6e0aaa91bcee4a3362ba395bf48`)
  - `wender/learn/replay.py` (blob SHA `e1dc0968b5e347a98e8428a0dc38349831a037cb`)
  - `wender/learn/multiwin_scorecard.py` (blob SHA `a3d3adcbce6f0279c20e2f8cadd7bdc509d69b4f`)
  - `tests/test_skill_replay.py` (blob SHA `732324f82d15ef82e3223ecc823b34228fb1b54d`)
  - `tests/test_jq2a_m7_c1_replay_scorecard_implementation.py` (blob SHA `7d38eed43b308d3e90e985ec6daf463f7baf9bac`)

## Evidence answers
- E0 (`request_index: 0`, SHA-256 of `wender/learn/replay.py` at ref `bridge/integration`):
  `8989657117a5bef4388d348f22383a449755a2aa251fba7c67c8b692875bf8ac`
- E1 (`request_index: 1`, verbatim line 25 of `wender/learn/replay.py` at ref `bridge/integration`):
  `def _match_node(node, predicate):`

## Changes
- `wender/learn/episode_spec.py`: Implemented `wa.learn.episode_spec` (Layer 2, owner `LEARN`, deps `["wa.state.schema"]`, book `HB-WA-s4-learn`) as exclusive production owner for `jq2b-j4-episode-spec`. Implemented `validate_spec` enforcing explicit descriptor limits, supported modes (`headless` and `xvfb`), positive duration days, non-empty identifiers, exact 64-hex initial checkpoint SHA-256, and mandatory injected checked calendar conversion of committed progress into authored game days. Implemented `validate_checkpoint` with trusted context, checking before-input resume indexing (`next_input_position`), non-negative stream sequences, positive order sequence ID, allocator policy match, trusted session reference, core RNG reference, consumed proposals digest, nullable presentation reference, and verifying that opaque checkpoint bytes remain in trusted injected storage. Implemented `EpisodeSession` lifecycle manager under invariants `INV J4 1` through `INV J4 4`, verifying core, RNG, calendar, content, schema, build, allocator, and initial digest before action, enforcing authored calendar horizon, tracking before-input resume indexing, rejecting ambiguous resends, preventing duplicate intent execution, computing deterministic simulation seals isolated from host telemetry (PID, elapsed time, RAM), and auditing persistence via `WriteSpy` to reject frame/pixel or receipt leakage. Implemented `verify_gate_g_j4_1` validating acceptance gate G-J4-1 with positive controls and negative contrasts.
- `tests/test_jq2b_j4_episode_spec_implementation.py`: Implemented 16 substantive public-path unit tests exercising `wender.learn.episode_spec` without test-local substitutes. Tests cover Gate `G-J4-1` positive control (pinned descriptor and reset digest) and negative contrasts (seed drift, build ID drift, absent calendar conversion); `INV J4 1` multi-factor reset authentication; supported mode capabilities; required explicit descriptor limits; `INV J4 2` authored calendar horizon progress conversion; `INV J4 3` before-input resume indexing, deduplication, and drift detection; `INV J4 4` deterministic simulation seal isolation from varying host telemetry; trusted storage opaque byte verification; `WriteSpy` pixel/receipt leakage rejection; inline Holdings source policy pause command and engine outcome fixtures; CDP web source policy actions; missing prerequisite `AUSENTE` failure; and exhausted sequence/limit incomplete evidence handling.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j4-episode-spec/a1/result.json`: Bridge result deliverable in single-line canonical JSON format with source binding and evidence answers.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j4-episode-spec/a1/report.md`: Builder execution and verification report.

## Test output observed
1. Gate test suite:
```
python3 -m unittest tests.test_jq2b_j4_episode_spec_implementation
```
Observed output:
```
................
----------------------------------------------------------------------
Ran 16 tests in 0.009s [VM]

OK
```
All 16 tests pass with 0 failures, 0 errors, 0 skipped, and 0 expected failures.

2. Offline source regression tests:
```
python3 -m unittest tests.test_skill_replay tests.test_jq2a_m7_c1_replay_scorecard_implementation
```
Observed output:
```
...............................
----------------------------------------------------------------------
Ran 31 tests in 1.920s [VM]

OK
```
All 31 tests pass with 0 failures, 0 errors, and 0 skipped.

3. Named mutation checks:
- Mutation 1: Seed drift between spec and execution context (gate rejected, reason: `seed_drift`).
- Mutation 2: Build ID drift between spec and execution context (gate rejected, reason: `build_drift`).
- Mutation 3: Absent calendar conversion (spec validation failed, reason: `spec_validation_failure`).
- Mutation 4: Tampered opaque checkpoint bytes in storage (checkpoint validation failed, reason: `checkpoint_validation_failure`).
- Mutation 5: Host telemetry variation (PID 100 vs 9999, elapsed 15s vs 120s, RAM 250MB vs 4000MB) verified to produce identical deterministic simulation seal.

## Limitations
- All tests and fixtures execute in RAM inside the VM using stdlib and numpy; no Godot engine binary, live Chromium, X server, or network sockets are launched.
- VM timings are reported strictly as VM execution duration, never as host hardware benchmarks.

## ABSENT
- Conductor admission binding: `AUSENTE` (held dispatch until proven).
- Host filesystem contract paths (`/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md`, `COMMANDS.md`, `CONTRACTS.md`): `AUSENTE` (treated as contract citations per instructions).
