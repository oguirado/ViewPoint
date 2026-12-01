# Builder Report: jq2b-j10-holdings-change-statistics (a1)

## Source evidence
- **Repository**: `oguirado/vision-engine`
- **Requested ref**: `bridge/integration`
- **Observed commit at `bridge/integration`**: `143a14de13ed523121c74553beb4fbd94fa79e4e` (task card metadata `observed_source_commit`: `2d9a4a0c76524e464de84ffc3196144d0b475741`)
- **Prompt nonce binding**: `PROMPT-ID jq2b-j10-holdings-change-statistics a1 02f57b6b6d5463af`
- **Files read via `gemini-spark-mcp` at ref `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j10-holdings-change-statistics/a1/task.md` (blob SHA `3a8dd9fa88111a9324f6f738849250e1159869c8`)
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j10-holdings-change-statistics/a1/task.json` (blob SHA `7664de25cc1535650356e2fc3c8518ee1b231ef0`)
  - `eval/v2x/per_window_detector.py` (blob SHA `4872165afdb5c3aeeb6dd4112c97eaf45071caf5`, SHA-256 `34a526659b19e10d1ad2ccbbd6cc60d6d45261484aa2656f04ff8b8f9127d87e`)
  - `eval/v2x/fl_v3.py` (blob SHA `b46d4bc29722181d92d6846c7642f80075e2d947`)
  - `eval/v2x/gm_bands_hv.py` (blob SHA `1f40bbcddd740305d7fd83286efb5eff0519fc09`)
  - `eval/v2eval/postpass.py` (blob SHA `0287657fecdc5e4301bcbeb6d84bdc4d551dad41`)
  - `eval/gui_synth/rng.py` (blob SHA `826499ba696d45f301c34a114acbd925029531d4`)
  - `tests/test_jq2a_m5_j1_per_window_gm_fl_state_isolation.py` (blob SHA `d7bb1c0a1ff2b16ab97db774ec60233c285cc836`)
  - `tests/test_jq2a_m5_j2_fl_v3_contextvar_op_accounting.py` (blob SHA `e1622cbc0c1764cb59e365f56b61081de5d5f14d`)

## Evidence answers
- **E0 (`request_index: 0`)**: `34a526659b19e10d1ad2ccbbd6cc60d6d45261484aa2656f04ff8b8f9127d87e`
- **E1 (`request_index: 1`)**: `"""Per-handle/epoch deterministic detector for already-classified S2 frames.`

## Changes
- `eval/v2eval/holdings_change_statistics.py`:
  - Implemented `describe_changes(baseline, candidate, protocol=None, ...)` returning descriptive integer differences (`differences` / `integer_differences`) and exact reduced rational fractions (`fractions` / `rational_fractions`) over `complete_case` sampling units (`sampling_unit="complete_case"`).
  - Preserved explicit `None` (`null`) for unavailable evidence and missing operation counters (`gm`, `fl`, and custom counters) rather than coercing `None` to `0`, and rejected `bool` values in integer counter fields.
  - Enforced `confidence_status = "AUSENTE"` and explicit `None` for `significance`, `p_value`, `interval`, `ope_certification`, `learned_reward`, and `economic_improvement` when a reviewed protocol is absent or unreviewed.
  - Implemented environment and generator provenance checks, unequal battery refusal (`status="REFUSED"`, `error="unequal_battery"`, `improvement_claimed=False`) with per-case exclusion reporting (`per_case_exclusions`), and negative controls for changed environment identity and duplicated correlated frames (ensuring neither strengthens evidence or inflates complete-case unit counts).
  - Implemented source-neutral corpus manifest construction and validation (`build_manifest`, `validate_manifest`), volatile `np.uint8` RAM case generation (`generate_case`) using read-only `SplitMix64` from `eval/gui_synth/rng.py`, lane-isolated evaluation (`evaluate_lanes`) satisfying `INV-J10-1` through `INV-J10-4`, source-neutral Holdings T2 command/observation validation (`SourceNeutralBoundary`, `make_holdings_command`, `validate_t2_command`, `validate_source_observation`), and `WriteSpy` / `forbid_pixel_persistence`.
  -Referenced dataset/score rules at `/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md:525` and `:531` and fixture scope at `/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md:764` and `:780`.
- `tests/test_jq2b_j10_holdings_change_statistics_implementation.py`:
  - Added 10 ordinary unit tests exercising the public API for Gate `G J10 4` (healthy independent control vs changed-environment, changed-generator, and duplicated-correlated-frame negative contrasts), null counters, unequal batteries and per-case exclusions, unreviewed protocol restrictions, `INV-J10-1` through `INV-J10-4`, all 11 case families, cache eviction, source-neutral Holdings T2 boundary, and `WriteSpy` pixel-persistence rejection.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j10-holdings-change-statistics/a1/result.json`:
  - Recorded single-line canonical machine-readable builder result and evidence answers.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j10-holdings-change-statistics/a1/report.md`:
  - Recorded builder report with source evidence, evidence answers, changes, VM test output, limitations, and ABSENT items.

## Test output observed
All test timings below are **VM** measurements from offline RAM fixtures and make no claim about host capacity or speed:
1. Acceptance gate module (`python3 -m unittest -v tests.test_jq2b_j10_holdings_change_statistics_implementation`):
   - `Ran 10 tests in 4.334s (VM) — OK` (0 skipped, 0 expectedFailure, 0 unexpectedSuccess, 0 errors, 0 failures).
2. Combined run with offline source tests (`python3 -m unittest -v tests.test_jq2b_j10_holdings_change_statistics_implementation tests.test_jq2a_m5_c1_detector_contexts_implementation tests.test_gui_synth_determinism`):
   - `Ran 22 tests in 24.937s (VM) — OK`.
3. Bound wave-1 test modules (`python3 -m unittest -v tests.test_jq2a_m5_j1_per_window_gm_fl_state_isolation tests.test_jq2a_m5_j2_fl_v3_contextvar_op_accounting`):
   - `Ran 13 tests in 2.016s (VM) — FAILED (errors=3)`: their pre-existing owner-conformance test methods pass dummy `uint8` 2D arrays as `tiles` to `PerWindowDetector.update`, which raises `DetectorInputError: tiles must match the exact S2 grid, dtype and Morton order` as required by the merged `PerWindowDetector` contract.

## Limitations
- Statistical confidence theorem, OPE certification, and learned reward remain `AUSENTE` / `None` without a reviewed protocol and proven theorem.
- Real Electron brokered publisher is `AUSENTE` until H2/H3.
- Conductor admission binding is `AUSENTE`; wave-2 consumer dispatch remains held until revision-bound earlier-wave owner gate receipts are verified by the host.
- All timings are VM-only diagnostics; host hardware throughput and live X11/CDP/Godot process execution are not evaluated here.

## ABSENT
- Reviewed statistical protocol and proven confidence theorem: `AUSENTE`.
- Real Electron brokered publisher (until H2/H3): `AUSENTE`.
- Conductor admission binding and host revision-bound gate receipts: `AUSENTE`.
- Host hardware timing and live-system measurements: `AUSENTE`.
