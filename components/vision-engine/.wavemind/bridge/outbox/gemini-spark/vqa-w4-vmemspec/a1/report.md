# Report: vqa-w4-vmemspec (attempt a1)

## Source evidence

All bound files and task inbox files were read from repository `oguirado/vision-engine` at ref `bridge/integration` via the connected GitHub MCP server (`gemini-spark-mcp` tools `get_file_contents`, `list_commits`, and `get_commit`).
- Requested ref: `bridge/integration`
- Dispatch tip commit on `bridge/integration`: `9b8643c79b067f343761a2ad6469408534fe1dc7`
- Task metadata `observed_source_commit` (`task.json:1`, `task.md:9`): `a87512a552c4e0ff966358292ffcb832cb23b36a` (parent of `9b8643c79b067f343761a2ad6469408534fe1dc7`; all 11 bound source files are byte-identical at both commits)

| File Path | Git Blob SHA-1 (`bridge/integration`) | SHA-256 of Exact Bytes | Lines |
|---|---|---|---|
| `.wavemind/bridge/inbox/gemini-spark/vqa-w4-vmemspec/a1/task.md` | `138573729500c1567d7936da30e4a136b5e9986c` | `bc6721df3581d6978d9941695f2797e817021c9f62f262df1f3d796a4ef45f93` | 42 |
| `.wavemind/bridge/inbox/gemini-spark/vqa-w4-vmemspec/a1/task.json` | `05296b50817b89ab9063cd2d4c78270fed4d0d9e` | `01b9ab237705202821c07877cd5fb12ef652e594bd8600816a18fd9836a3c033` | 1 |
| `vmem/store.py` | `78ce08fc342d6a937a6d29694cae2966f19fee95` | `197550621c13fea7d4a8074c3cd7c4aa8df8f6485b1eab40d8058e2087fa1940` | 263 |
| `vmem/units.py` | `4a7c38594b9fa49c34cdf353f067fe7891e72dda` | `a548394f5029f00849aa8adc0e25f6d1b418f6559fd4c47a31b15f710c0d212b` | 320 |
| `vmem/ingest.py` | `a8060aaf0507140812448db5343a70340382d98c` | `73e564c60b197a5383f80a2a73fd547350c21dac0d7d763f5402a3bd09a3663a` | 390 |
| `vmem/receipts.py` | `b59a905ba5a58bda3fed64005ba8654271d2ae64` | `6651842fd17680f49d706cbfd89c9592bbc75cfe605a932ae65c62ef0dc50dab` | 193 |
| `vmem/tiers.py` | `94a19628148aaa2191487e30b4230c77ce43b2d6` | `106397c2e1a9d666725d132002b3a3ba73240758829cf9e716eae5d5d3fa31b7` | 75 |
| `vmem/blobs.py` | `801646e3dec2f03586a1e38c72d705231aea26f4` | `741b51de65fb5f8c8e6133b4bef011829a2b73b1a995169a6b40f9c849e93197` | 137 |
| `vmem/compact.py` | `23c100fdbe8f508fabde361cee48c2e283a02cee` | `9fe6bdf1b2beae4105040d4e8e3c5eec1a4159ee5b2227c19bbcf3a4e3843a5e` | 130 |
| `vmem/router.py` | `66cba47739e07282c04df5882c920050aa95d0f0` | `d3ef21f55a07e273ea439da373b6e0cd2ca2459cf547bca947aa5df7cabc8248` | 453 |
| `vmem/gates.py` | `bebf34c667c39a924482ccf32f0944cd72d61183` | `867ea92a88ef5b08439c4784201f8041d82c58e85bfa8cbba4de8db2c0f077e2` | 185 |
| `vmem/cli.py` | `6715f01a850af0e940d07614633c8bab427453e3` | `cee8febdd28860ef62a14c1eef70f75eac89a63e13ff1dac9ad88bc66de95c04` | 112 |
| `AGENTS.md` | `203953c5cbcbe9c0e7f3da800f4aa0ccd93ac825` | `2a340761268320a0df8f2625d6ca7ed9ca6f4a2261fd97e1b57dc11717317d8a` | 57 |

### Reported instruction conflicts (per SAFETY rule)
1. `AGENTS.md:51` states: `Work only on a branch web/<tool>/<task-id>; open a PR; never push to main.` The dispatch prompt states: `Create branch bridge/vqa-w4-vmemspec/a1 from ref bridge/integration. Commit only to that branch.` Followed the dispatch prompt and used branch `bridge/vqa-w4-vmemspec/a1`.
2. `AGENTS.md:53` instructs running `python3 tools/gates.py --all`, `python3 tools/build_catalogue.py --check`, and `unittest` before opening the PR, whereas the dispatch prompt restricts reading strictly to the 11 bound source files via the GitHub MCP server. Followed the dispatch prompt.

## Evidence answers

- **E0 (`request_index: 0`)**: `a548394f5029f00849aa8adc0e25f6d1b418f6559fd4c47a31b15f710c0d212b`
- **E1 (`request_index: 1`)**: `# @module {"id":"vm.store","layer":5,"stage":"S7","owner":"VMEM","deps":["vc.canon","vc.errors","vm.blobs","vm.receipts"],"book":"HB-VC-s7-vmem"}`

## Changes

- `docs/spec/VMEM_SPEC.md`: Wrote the complete specification of `vmem/` covering package boundaries, store layout and generations (`vmem/store.py`), `vmem.unit/v1` schema and validation rules (`vmem/units.py`), spool ingestion and appearance deduplication (`vmem/ingest.py`), hash-chained journal and receipts (`vmem/receipts.py`), storage tiers (`vmem/tiers.py`), content-addressed blobs (`vmem/blobs.py`), FG-preserving compaction (`vmem/compact.py`), router query ladder V0–V4 (`vmem/router.py`), verification gates (`vmem/gates.py`), and all 14 CLI subcommands with arguments and exit codes (`vmem/cli.py`), with `file:line` citations and an explicit `ABSENT` section.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w4-vmemspec/a1/report.md`: Recorded source evidence, evidence answers, changes, test output observed, limitations, and `ABSENT` items.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w4-vmemspec/a1/result.json`: Emitted single-line canonical bridge result JSON with nonce `a61b095d1acbb7da` and evidence answers E0 and E1.

## Test output observed

- Local verification of `test -s docs/spec/VMEM_SPEC.md` and `file:line` citation bounds check against the 11 bound files exited with code `0` (`docs/spec/VMEM_SPEC.md` is non-empty, 240 lines).
- Full repository test suite (`python3 -m unittest discover -s tests -t .`) was not executed because the task restricts reads to the 11 bound source files via the GitHub MCP server.

## Limitations

- In this environment, the MCP client wrapper around `get_file_contents` surfaces only the first text block (`successfully downloaded text file (SHA: <blob_sha>)`) and drops the embedded resource block. The exact contents of all 11 bound source files and the inbox task files were obtained via `get_commit(detail="full_patch")` on the commits in the history of `bridge/integration` and cryptographically verified against the exact Git blob SHA-1 digests returned by `get_file_contents(..., ref="bridge/integration")` (all 11 matched 100%).

## ABSENT

The following items referenced by the bound source files are not defined within the 11 bound source files at `bridge/integration` and are marked `ABSENT`:
1. **`vmem/gen.py` (`from . import gen as G` at `vmem/store.py:9`, `vmem/gates.py:8`)**: Internal implementation of `G.read_manifest`, `G.manifest_sha`, `G.gen_dir`, `G.current_gen`, `G.cleanup_unacked`, `G.list_gens`, `G.gen_name`, `G.publish_gen`, `G.flip`, `G.in_window`, `G.delete_gen`, `G.POINTS`, `G.VM_GEN_KEEP`, and `GEN_MAX` (`ABSENT`).
2. **`vmem/__init__.py`**: Not in the bound source files (`ABSENT`).
3. **`visioncore` modules (`canon`, `errors`, `ids`, `layout`, `schemas`)**: Internal definitions of `canon.loads`/`dumps`/`sha256_bytes`/`sha256_obj`, `VqaError`/`result_obj`/`result_line` and full `code -> rc` mapping table, `ids.parse_any`/`track_key`/`unit_id`/`region_id`/`cross_cite`/`global_id` regexes, and `layout.UNIT_LAYERS`/`UNIT_PINS`/`CLS`/`VERDICTS`/`TILE_SIZE`/`TILE_FIELDS`/`TILE_FMT`/`unpack_tile`/`grid_params`/`unmorton` (`ABSENT`).
4. **Tier `L0` in `vmem/tiers.py`**: Listed in `TIERS = ("L0", "L1", "L2")` (`vmem/tiers.py:9`), with no further constants or classes in `vmem/tiers.py` (`ABSENT`).
5. **Router abstention code `"b"` and ladder level `"V2"` in `vmem/router.py`**: Letter `"b"` is omitted from `ABSTAIN` (`vmem/router.py:23–24`) and level `"V2"` is omitted from `levels` in `answer` (`vmem/router.py:431`) (`ABSENT`).
6. **Gates `g_determinism`, `g_cache_stable`, and `g_privacy` enforcement in `vmem/gates.py`**: `g_determinism` and `g_cache_stable` are declared in `ABSENT = ("g_determinism", "g_cache_stable")` (`vmem/gates.py:3, 22, 180`), and `_g_privacy` is a deferred no-op returning `True` (`vmem/gates.py:3, 145–146`).
