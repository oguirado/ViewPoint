# Builder Report: `jq3-r-r2-g2-vision-stdlib-frame-property-fuzzer` (Attempt `a1`)

## Source evidence
Read from repository `oguirado/vision-engine` at ref `bridge/integration` via the custom GitHub MCP server (`observed_commit`: `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`, task dispatch `observed_source_commit`: `23bf0f38ad5f899a1c9560aa407746d4d61470bb`):
- `.wavemind/bridge/inbox/gemini-spark/jq3-r-r2-g2-vision-stdlib-frame-property-fuzzer/a1/task.md` (blob SHA `b0f2941ca749a9639b1cd677dc4e82a7e4d0d30d`)
- `.wavemind/bridge/inbox/gemini-spark/jq3-r-r2-g2-vision-stdlib-frame-property-fuzzer/a1/task.json` (blob SHA `aaacf4c8d5489c500df2273f55445bb381314b9c`)
- `vadapt/x11_ramcap.py` (blob SHA `8205a8e998c23d8c1eb5741ef00182461e0398d2`, 34,137 bytes)
- `eval/v2eval/postpass.py` (blob SHA `0287657fecdc5e4301bcbeb6d84bdc4d551dad41`, 13,604 bytes)
- `tests/test_v2x_gm_bands_hv.py` (blob SHA `41442d5ac5d9f1cb34c39725273dd04fa7689191`, 9,426 bytes)
- Producer modules also verified at `bridge/integration`: `vadapt/xfb.py` (blob SHA `b8a92fc11ab27489bcd51447dc96a33c791613c6`) and `eval/v2x/gm_bands_hv.py` (blob SHA `1f40bbcddd740305d7fd83286efb5eff0519fc09`).

## Evidence answers
- **E0 (`request_index` 0 — SHA-256 of `vadapt/x11_ramcap.py` at ref `bridge/integration`)**:
  `5d1c868790d85c6010277e38d5c7fd46ee91784ce4dd5b1d991907065878f0e3`
- **E1 (`request_index` 1 — verbatim line 451 of `vadapt/x11_ramcap.py` at ref `bridge/integration` without line terminator)**:
  `                        if s.frames >= (1 << 64) - 1:`

## Changes
- `eval/v2eval/frame_property_fuzzer.py`:
  - Implemented `SplitMix64` with explicit 64-bit integer state (`state`, `snapshot()`, `restore()`, `clone()`, `next_u64()`, `split()`, `randint()`, `choice()`, `chance()`, `randbytes()`, `uint8_luma()`, `uint8_rgb()`) and strict exact-integer guards (`require_exact_int`).
  - Implemented `SeedTree` and `FramePropertyFuzzer` for deterministic seed splitting across independent `"frame"`, `"xwd"`, and `"motion"` domains and $O(1)$ replay by `(seed, case_index)` (`replay_case`).
  - Implemented `generate_xwd_case` and `build_xwd_buffer` generating odd widths, non-zero row padding (`pad_bytes`), opposite byte order (`byte_order` and `bitmap_bit_order` in `{0, 1}`), `TRUECOLOR`/`DIRECTCOLOR`, extra header sizes, colormap entries, invalid extents, and short/overlong buffers strictly in RAM.
  - Implemented independent Python-integer XWD extent, header-precedence, and RGB24 conversion oracles (`independent_xwd_extent_oracle`, `independent_xwd_rgb24_oracle`).
  - Implemented `generate_motion_band_case`, `independent_motion_extent_oracle`, `independent_consensus_oracle`, `independent_tile_sums_oracle`, and `independent_projection_pairs_ops_oracle` using Python integers.
  - Implemented `generate_frame_case`, `independent_precedence_oracle`, and `verify_stream_ownership` for RAM RGB ownership and postpass claim/veto precedence.
  - Implemented `hierarchical_shrink` across `XwdCase`, `MotionBandCase`, and `FrameCase` with guaranteed finite termination and preservation of the exact invalidity or oracle-disagreement signature.
  - Implemented `run_capture_wrap_boundary_probe` with injectable seams and in-RAM ring writer/reader fixtures to verify sequence exhaustion refusal at `(1 << 64) - 1`.
- `tests/test_jq3_r_r2_g2_vision_stdlib_frame_property_fuzzer.py`:
  - Embedded a self-contained in-memory AST mutation harness selecting sites by qualified AST scope, unique containing expression, and structural selector, preserving module/context state and setting `sys.dont_write_bytecode = True`.
  - Verified deterministic seed splitting, explicit RNG state snapshot/restore, multithreaded barrier/OPS isolation with zero thread leaks, $O(1)$ replay by `(seed, case_index)`, hierarchical shrink termination with preserved invalidity and oracle disagreement, single-condition negatives, and AST mutant kills including named catalogue contrasts `M-vadapt-x11-ramcap-1` (`1 << 64` -> left) and `M-vadapt-x11-ramcap-2` (`(1 << 64) - 1` -> right), `_projection_pairs` OPS accounting (`_add_ops((hi - lo) * w * 2)`), and `_tile_sums`.
- `.wavemind/bridge/outbox/gemini-spark/jq3-r-r2-g2-vision-stdlib-frame-property-fuzzer/a1/result.json`: Builder result metadata and evidence answers.
- `.wavemind/bridge/outbox/gemini-spark/jq3-r-r2-g2-vision-stdlib-frame-property-fuzzer/a1/report.md`: Builder execution report.

## Test output observed
Executed in VM against `bridge/integration`:
```text
$ python3 -m unittest tests.test_jq3_r_r2_g2_vision_stdlib_frame_property_fuzzer
............
----------------------------------------------------------------------
Ran 12 tests in 3.608s (VM)

OK
```
Zero skipped tests, zero `expectedFailure`, zero unexpected successes.

## Limitations
All timings reported above are VM measurements (`VM`). Host hardware timing measurements are `AUSENTE`.

## ABSENT
- Host (non-VM) timing measurements: `AUSENTE`.
