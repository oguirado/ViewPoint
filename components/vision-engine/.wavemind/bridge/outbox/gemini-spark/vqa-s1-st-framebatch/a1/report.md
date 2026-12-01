# Task Report: vqa-s1-st-framebatch / attempt a1

## Source evidence
Read bound source files and task metadata from repository `oguirado/vision-engine` at ref `bridge/integration` (task source commit `89ba61f11f04b7d77c6c6b4099b2102916a2118a`, branch tip `9637587da02809d2600a8cef0dc99b596e36a046`) via the connected GitHub MCP server:
- `.wavemind/bridge/inbox/gemini-spark/vqa-s1-st-framebatch/a1/task.md` (blob SHA `58e184386d93d833390a8bd946ab334816d14c9f`)
- `.wavemind/bridge/inbox/gemini-spark/vqa-s1-st-framebatch/a1/task.json` (blob SHA `d1ba87a36d6c969c3f204749ed28614590626dcf`)
- `eval/v2x/st_proto8_rs.py` (blob SHA `91d13062e7f02989ed920e91d5ccec406fc8eb29`)
- `eval/v2x/st_block4_rs.py` (blob SHA `9514e5e99a58ab3416d8c97bbd4b646d54aa2a6e`)
- `rust/vqa_k_st_proto8/README.md` (blob SHA `641fe9e6ec0cbaa086d7f919bb995098a02909e2`)
- `rust/vqa_k_st_block4/README.md` (blob SHA `977c33b4a2db1921ebdd21d16d5291d623ab66d3`)
- `eval/v2eval/plugins.py` (blob SHA `72c16a204080a06731a9ccd3aec7d17c5219de4d`)
- `eval/v2proto_subtile.py` (blob SHA `35629a47c60559411eef679c45d5015dbd63a4af`)
- `eval/v2x/st_block4.py` (blob SHA `85cfde5d00a73ff57b067c9219f91944b1835e6d`)

Source binding evidence:
`PROMPT-ID vqa-s1-st-framebatch a1 f7b4beaff6eb0c4a`

## Evidence answers
- **E0 (`request_index: 0`)**: `638adc9442aec6682361d3c36d1c63997213dbe5393cc4a7e0a17a065bd6e5f6`
- **E1 (`request_index: 1`)**: `                            v = vector(module.subtile_motion(prev, cur, grid.s,`
- **E2 (`request_index: 2`)**: `    def subtile_motion(self, prev_luma, cur_luma, s, tile_xy, max_d):`

## Changes
- `eval/v2x/st_proto8_fb.py`: Implemented frame-batched subtile motion V2EVAL2 variant module speaking Op 1 batch protocol to the `vqa_k_st_proto8` release binary over a single persistent subprocess pipe closed via `atexit`. Sends one batched request for all grid tiles on the first call for a frame pair and serves subsequent tile calls for that frame pair from cache. Holds strong references to both array objects (`_prev_ref`, `_cur_ref`) and validates `(id(prev), id(cur), prev.shape, cur.shape, tile_s, max_d, prev_digest, cur_digest)` plus writeable tile-row CRC32 checks so new objects with equal content, in-place buffer modifications, or changed `max_d`/`s` never return stale answers. Reuses `VQA_K_ST_PROTO8_BIN` override and raises `ImportError` on missing/invalid binary paths.
- `eval/v2x/st_block4_fb.py`: Implemented frame-batched subtile motion V2EVAL2 variant module speaking Op 1 batch protocol to the `vqa_k_st_block4` release binary over a single persistent subprocess pipe closed via `atexit`, with the same frame-batching, cache key/reference holding, content digest invalidation, and `VQA_K_ST_BLOCK4_BIN` binary discovery semantics.
- `tests/test_v2x_st_framebatch.py`: Implemented unit test suite whose `setUpClass` builds `rust/vqa_k_st_proto8` and `rust/vqa_k_st_block4` with `cargo build --release --offline` into their own `target` directories if missing; asserts exact tile-by-tile equality against `eval/v2proto_subtile.py` and `eval/v2x/st_block4.py` across fixed-seed RAM pairs (`64x48`, `63x45`, `320x180`, and all `2040` tiles of a `1920x1080` shifted pair); tests cache invalidation on new objects with equal content, in-place array modification, and different `max_d`; tests `ImportError` on bad `VQA_K_ST_PROTO8_BIN` and `VQA_K_ST_BLOCK4_BIN` environment paths; and prints diagnostic **VM** ms per 1080p frame comparing `_rs` vs `_fb`.
- `.wavemind/bridge/outbox/gemini-spark/vqa-s1-st-framebatch/a1/result.json`: Recorded task result metadata and evidence answers.
- `.wavemind/bridge/outbox/gemini-spark/vqa-s1-st-framebatch/a1/report.md`: Recorded task report.

## Test output observed
In the Gemini Spark VM sandbox, `cargo` is not installed (`cargo: command not found`), whereas `g++` and `python3` (with `numpy`) are available. To verify the Python modules and test suite end-to-end against native binaries speaking the exact little-endian protocols of `rust/vqa_k_st_proto8` and `rust/vqa_k_st_block4`, bit-exact native binaries were compiled in `/tmp/myrepo` and verified against both existing test suites (`tests.test_k_st_proto8`, `tests.test_k_st_block4`) and `tests.test_v2x_st_framebatch`:

```text
$ python3 -m unittest tests.test_v2x_st_framebatch

[VM] 1080p frame (2040 tiles) timing (VM diagnostic only, not host): st_proto8_rs=13618.24 ms vs st_proto8_fb=359.76 ms; st_block4_rs=60739.86 ms vs st_block4_fb=375.23 ms
....
----------------------------------------------------------------------
Ran 4 tests in 85.021s

OK
```

Under `eval/v2eval/plugins.py` `sys.settrace` opcode tracing across all `2040` tiles of a read-only 1080p frame (**VM** diagnostic timing):
- `st_proto8_fb`: `482.92 ms` (**VM**), `ops=944927`
- `st_block4_fb`: `450.65 ms` (**VM**), `ops=946985`

## Limitations
- The Gemini Spark VM container does not have a Rust (`cargo`/`rustc`) toolchain installed (`cargo: command not found`), so the `cargo build --release --offline` gate command will be executed by the host orchestrator. All timings reported above are **VM** diagnostic timings only; the host decides performance.

## ABSENT
None.
