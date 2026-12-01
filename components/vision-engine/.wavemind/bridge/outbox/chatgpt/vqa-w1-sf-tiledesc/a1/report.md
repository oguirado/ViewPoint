# vqa-w1-sf-tiledesc / a1

## Source evidence

`PROMPT-ID vqa-w1-sf-tiledesc a1 5b813d4244cf63f0`

- Repository: `oguirado/vision-engine`.
- Requested source ref: `bridge/integration`.
- Observed and rechecked source commit: `9637587da02809d2600a8cef0dc99b596e36a046`.
- Surface: `chatgpt-mcp`; role: `builder`.
- Destination branch: `bridge/vqa-w1-sf-tiledesc/a1`; PR base: `bridge/integration`.
- Read the attached prompt locally, then read both task files with the GitHub connector at the explicit requested ref before the bound source files.
- Task files: `.wavemind/bridge/inbox/chatgpt/vqa-w1-sf-tiledesc/a1/task.md` and `task.json` in that same directory.
- The task metadata records an earlier dispatch source commit, `ab0dafceb6ee16b68d75a11730403317196e65bf`. This result binds to the actual integration head observed in this session, as the operator requested.
- Every repository file read passed its ref explicitly. All source mirrors were verified by recomputing Git's blob SHA-1 over exact UTF-8 or decoded base64 bytes. No default-branch content was used.
- The connector exposed explicit-ref file reads, branch creation from a commit, per-file creation/update on an explicit branch, and PR creation before any GitHub write.
- No instruction conflict was found between the task card and the attachment. The README describes existing gm/fl/st variants; the attached task explicitly authorizes the additional sf API and its separate harness.

Bound files read at that ref:

| Path | Observed Git blob SHA-1 |
|---|---|
| `eval/v2x/README.md` | `f1d0f0b9cf431d7df23de9afca451f19ec393ce0` |
| `visioncore/desc.py` | `2287e5da447e227e0a6c298b60ea9008fead5d1e` |
| `visioncore/layout.py` | `170fdcd9294f5fb106e64f6c8b09eec3b8aa8eaf` |
| `visioncore/grid.py` | `e754ed3462ec980e41c419db0e8e06f576ba6cdd` |
| `eval/gui_synth/scenes.py` | `e8b120d1363b72d2786d89389b7741c8ca7952fc` |
| `eval/gui_synth/gen.py` | `2d806f52b9102d8df8151c2425f0920ff7a7fab6` |
| `eval/gui_synth/splits.py` | `4224f73e84055915514c392f9346b00672d025ef` |
| `docs/spec/S1_DESCRIPTOR_SPEC.md` | `f55c337a6a33aee4bbdc2dd30135aca9c8b2a488` |

Supporting files read at the same explicit ref for VM execution: `visioncore/{__init__,params,errors,ids,canon}.py`, `eval/__init__.py`, `eval/v2x/__init__.py`, `eval/gui_synth/{__init__,rng,raster,font}.py`, `tests/__init__.py`, `tests/test_desc.py`, and `tests/test_adv_v2x_contract.py`. All 37 existing gm/fl/st Python modules listed by the connector in `eval/v2x` at that ref were also mirrored unchanged, so the adversarial discovery failure below was not hidden by an incomplete directory.

## Evidence answers

### E0 — request_index 0

Verbatim `visioncore/layout.py` line 95, without the line terminator:

```text
TILE_FIELDS = ("morton", "cls", "flags", "y_q4", "co_h", "cg_h", "sig_q4", "grad_q6",
```

### E1 — request_index 1

SHA-256 of the exact bytes of `visioncore/desc.py`, fetched as base64 at `bridge/integration`, decoded and verified against Git blob `2287e5da447e227e0a6c298b60ea9008fead5d1e`:

```text
ab9d88f420e302aa2996842a2919a098b5e55a02b06bb3944742318734428a88
```

The file is 8,870 bytes. These answers were computed from connector content, not inferred from the specification.

## Changes

### `eval/v2x/sf_tiledesc.py`

Adds the common `screen_fingerprint`, `fingerprint_distance`, `same_screen` API and integer `SF_THRESHOLD = 1002`.

The immutable bytes payload contains an 18-byte versioned header, a 780-byte spatial layout code and a sorted set of exact 64-bit tile hashes. The layout pools actual S1 `y_q4` and `edge` fields over 8 by 6 coarse cells using the Grid's Morton-to-spatial coordinates. Unary codes quantize luma at 32 Q4 units and edge density at 64 units; their Hamming distance reflects quantized magnitude changes. All constants and engine field references have file:line citations in the module docstring.

A single grid's exact tile hashes lose almost all overlap under a sub-tile scroll. The bag therefore includes exact `describe` hashes at every horizontal and vertical offset below the original tile size. Auxiliary shifted frames use the original Grid and omit tiles crossing the shifted valid boundary. The distance adds layout Hamming distance to integer set-Dice dissimilarity scaled to 1000. No scene identity, kind, k, split metadata or pixel samples are encoded in the fingerprint.

This deliberately costs up to `2*s-1` full descriptor calls per frame: 31 with the default 16-pixel tiles. The byte size and VM cost are exposed rather than represented as a compact or fast production implementation.

### `eval/screen_id_eval.py`

Adds a reusable `evaluate` function (also `run`) and CLI with repeatable `--variant`, `--per-kind` default 2, `--frames` default 8, `--size W H` default 640 360, and `--out`. Optional repeatable `--kind` supports small runs.

The harness enforces DEV seeds 0 through 63 before building scenes, always calls `build(..., split="DEV")`, streams `render` in RAM, and supplies each variant its own array view backed by immutable RAM bytes. It checks metadata preservation and the public return contracts. Failed variants preserve error details in VM diagnostics and expose no partial competitive metrics.

It counts every unordered frame pair within eligible scenes, all unordered first-frame pairs across distinct scenes, per-kind and kind-pair statistics, separate transition rows, and exact bytes-payload size. Undefined rates are null. Per-kind separation rows count a cross-kind pair once for each endpoint kind and must not be summed.

Canonical metric JSON is deterministic. Actual wall time cannot be deterministic, so the CLI emits it separately as canonical JSON on stderr, explicitly labelled `VM`; the output metrics record this location and policy. Python callers can receive the same diagnostics in a separate mapping.

### `tests/test_v2x_sf_tiledesc.py`

Adds 16 unittest regressions covering the required zero-distance, determinism, unmodified input, one-tile caret, distinct synthetic layouts and tiny two-kind/three-frame harness run. Additional concrete coverage includes noncontiguous/read-only inputs, partial tiles, one-axis sub-tile scroll, alternating one-level AA changes, identical tile bags in different spatial layouts, exact pair denominators, transition exclusion, undefined metrics, DEV-bound refusal, malformed variant outputs, input metadata mutation isolation and reproducible canonical CLI JSON.

All synthetic fixtures stay in RAM. Temporary test files contain JSON metrics only.

### `.wavemind/bridge/outbox/chatgpt/vqa-w1-sf-tiledesc/a1/result.json`

Records the exact operator identifiers, nonce, observed source binding, both evidence answers and all five allowed changed paths, with every `sha256` field null. It is a single JSON line with no trailing newline.

### `.wavemind/bridge/outbox/chatgpt/vqa-w1-sf-tiledesc/a1/report.md`

This evidence, implementation, validation and limitations report. These five paths are the entire intended change set, with one connector commit per file.

## Test output observed

### Final requested command — VM

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_v2x_sf_tiledesc tests.test_desc tests.test_adv_v2x_contract
```

```text
.............................E
======================================================================
ERROR: setUpClass (tests.test_adv_v2x_contract.TestAdvV2xContract)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/106a07d3a101/vision-engine/tests/test_adv_v2x_contract.py", line 68, in setUpClass
    cls.gm_mods, cls.fl_mods, cls.st_mods = discover_v2x_modules()
                                            ^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/106a07d3a101/vision-engine/tests/test_adv_v2x_contract.py", line 29, in discover_v2x_modules
    gm_mods.append((name, importlib.import_module(f"eval.v2x.{name}")))
                          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/importlib/__init__.py", line 90, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1331, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 935, in _load_unlocked
  File "<frozen importlib._bootstrap_external>", line 999, in exec_module
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "/workspace/scratch/106a07d3a101/vision-engine/eval/v2x/gm_proto_rs.py", line 20, in <module>
    raise ImportError(
ImportError: vqa_k_gm_proto binary not found at /workspace/scratch/106a07d3a101/vision-engine/rust/vqa_k_gm_proto/target/release/vqa_k_gm_proto or via VQA_K_GM_PROTO_BIN. Build it with: cargo build --release --offline in rust/vqa_k_gm_proto

----------------------------------------------------------------------
Ran 29 tests in 0.585s

FAILED (errors=1)
```

All 16 new tests and 13 existing descriptor tests completed successfully. The existing adversarial suite aborted in `setUpClass` while importing `gm_proto_rs`; no adversarial test cases ran. That module requires a Rust executable absent from this VM. The same failure was observed before implementation. No unrelated source, adapter, test-discovery rule or binary was changed to suppress it.

### Collection gate command — VM

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_v2x_sf_tiledesc tests.test_desc
```

```text
.............................
----------------------------------------------------------------------
Ran 29 tests in 0.682s

OK
```

The environment variable prevents Python bytecode cache files; the unittest commands and test modules are otherwise the requested ones. These are observed VM test outcomes, not orchestrator acceptance.

### Final default DEV evaluation

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m eval.screen_id_eval --variant eval.v2x.sf_tiledesc --out /tmp/vqa-w1-sf-tiledesc-default.json
```

This used all 12 kinds, k values 0 and 1, 8 frames per scene and 640 by 360 RGB frames: 24 scenes and 192 frames. Exit status was 0.

- Same-screen recall: **560 / 560**, or **1,000,000 ppm**.
- Different-screen separation: **276 / 276**, or **1,000,000 ppm**.
- Eligible within-scene distances: 0 through 1000.
- Different-scene first-frame distances: 1005 through 1103.
- Fingerprint payload: **205,070–219,158 bytes**, mean floor **219,011 bytes** across 192 fingerprints; 42,050,224 total bytes of fingerprint payload sampled.
- Transition scenes remain excluded from recall. Their decisions below are rates, not correctness labels.

| Kind | Ground-truth treatment | Predicted same / within-scene pairs | Maximum distance |
|---|---|---:|---:|
| `aa_jitter` | same-screen | 56/56 | 1000 |
| `canvas_anim` | same-screen | 56/56 | 287 |
| `caret_blink` | same-screen | 56/56 | 0 |
| `caret_move` | same-screen | 56/56 | 27 |
| `scroll_h` | same-screen | 56/56 | 780 |
| `scroll_large` | transition; excluded | 46/56 | 1087 |
| `scroll_page` | transition; excluded | 0/56 | 1087 |
| `scroll_small` | same-screen | 56/56 | 616 |
| `scroll_smooth` | same-screen | 56/56 | 600 |
| `static_clean` | same-screen | 56/56 | 0 |
| `typing` | same-screen | 56/56 | 53 |
| `window_drag` | same-screen | 56/56 | 369 |

Actual VM diagnostics from that CLI run:

```json
{"frames_rendered":192,"label":"VM","render_and_readonly_copy_wall_time_ns":137600534,"scene_build_wall_time_ns":1251050,"schema":"vision-engine.screen-id-eval/v1/diagnostics","total_wall_time_ns":40019939606,"unit":"ns","variants":{"eval.v2x.sf_tiledesc":{"comparison_calls":948,"comparison_wall_time_ns":3799271672,"fingerprint_calls":192,"fingerprint_wall_time_ns":36066906346,"label":"VM","setup_wall_time_ns":6362974,"status":"OK"}}}
```

Total elapsed wall time was **40,019,939,606 ns VM** (about 40.02 seconds). The host decides performance; this is diagnostic only. The repeated CLI test separately verified byte-identical metric files while actual VM timing was emitted to stderr.

### Additional DEV and synthetic checks

After the final edge refinement, two faster `scroll_h` scenes, k=2 and k=5, were checked with 8 frames at 640 by 360. Each yielded **27/28** same-screen decisions: **54/56 combined**. Only pair (0,7) failed, with distance **1210** for k=2 and **1193** for k=5. These pairs span 672 horizontal pixels in a 640-pixel viewport and share no viewport content. They were retained as failures under the task's same-screen ground truth. This targeted run took **3,010 ms VM**.

A field-level separation check over 72 DEV first frames (all 12 kinds, k=0..5) found every one of the **2,556** different-scene layout comparisons above the two-bit turnover allowance: minimum Hamming distance 4. Eleven additional synthetic alternating-AA fixtures had zero changed luma bits and at most one changed edge bit with the final 64-unit edge step.

### Earlier failures and development observations retained

- Baseline command `python3 -B -m unittest tests.test_desc tests.test_adv_v2x_contract`: 13 tests, **0.112 seconds VM**, then the same missing-`vqa_k_gm_proto` import error; exit 1.
- Initial requested run after the first 13 new tests: 26 tests, **0.563 seconds VM**, then that same pre-existing adversarial discovery error; exit 1.
- A prototype with only one grid alignment separated default first frames but failed most unaligned small-scroll comparisons. AA could lose all exact-hash overlap with only two layout-bit changes, while default different-scene Hamming distances began at seven. This motivated axis-phase coverage.
- The first phase-covered implementation, with edge step 16, achieved 560/560 default recall and 276/276 separation. Its payloads were 205,142–219,230 bytes and the full experiment took **39,260 ms VM**.
- Additional DEV k=2..5 checks with that earlier edge step produced 112/112 each for AA, small scroll, smooth scroll and window drag, but 104/112 for horizontal scroll; all 190 different-screen pairs separated. That experiment took **29,458 ms VM**.
- The new high-noise alternating-AA regression then failed: **29 tests in 0.574 seconds VM; FAILED (failures=1)** at `test_alternating_one_level_aa_change_keeps_identity`, `self.assertTrue(sf.same_screen(left, right))`. The observed distance was 1005: zero luma-bit changes and five edge-bit changes against threshold 1002.
- Edge step 32 still produced up to four changed bits over the extra AA fixtures; step 64 reduced this to at most one and preserved the 2,556-pair field-level separation check. The final implementation and tests pass that previously failing fixture. The final fast-scroll check above also resolved the earlier 480-pixel-displacement misses, leaving only the two 672-pixel misses.
- An exploratory uniform +1 exposure change in the earlier version failed at synthetic base gray levels 31 and 127 (distance 1039), but passed at 20, 64 and 240 (distance 1000). Absolute-luma boundary sensitivity remains documented; global exposure normalization was not added.
- Setup diagnostic: `github_fetch_file` rejected the directory `eval/v2x` with `InvalidInputException: GitHub path points to a directory, not a file: oguirado/vision-engine/eval/v2x`. The connector's directory GET with the explicit integration ref succeeded; all required file reads succeeded.
- Setup diagnostic: one local batch exceeded the shell argument limit: `exec-server rejected request (-32603): Argument list too long (os error 7)`. Smaller batches materialized the exact unchanged sources successfully, with Git blob verification.

## Limitations

1. The final observed nonoverlapping fast-horizontal-scroll failures above remain same-screen false negatives. Diagonal global shifts have less phase support because only individual axes are expanded.
2. The approximately 219 KB default payload and 31 descriptor passes per frame are substantial. No claim of interactive host performance is made; larger engine tiles cost more.
3. This is an image-similarity heuristic. Close lookalikes, quantization boundaries, wholesale content replacement, very small images and possible 64-bit hash collisions can cause errors. The threshold does not establish semantic identity.
4. Default caret_blink clips are short: the eight-frame run does not cover a full blink cycle for both default scene parameters. The separate one-tile caret mutation regression exercises the required local change directly.
5. The harness invokes variants in-process. Exceptions and public API contract failures are isolated, but it does not supply a process crash barrier or timeout. Supported composite fingerprint encodings are documented; bytes use exact native payload length.
6. Reproducible metric JSON and actual runtime necessarily have separate outputs. No observed timing is represented as deterministic.
7. The collection gate passing and a PR being opened mean ready for collection. Only the orchestrator determines acceptance.

## ABSENT

- Full adversarial-suite execution: absent because the existing native executable dependency is unavailable in this VM.
- Host performance measurements and orchestrator acceptance: absent.
- GATE or TEST evidence: absent; neither split was generated.
- Production-application coverage or a universal semantic-identity guarantee: absent.
- No bound source file or requested evidence answer is absent.

READY_FOR_COLLECTION vqa-w1-sf-tiledesc a1
