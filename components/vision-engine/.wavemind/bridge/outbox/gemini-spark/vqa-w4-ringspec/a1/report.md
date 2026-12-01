# Builder Report: `vqa-w4-ringspec` (`a1`)

## Source evidence

All bound files and task inbox files were read from repository `oguirado/vision-engine` at `ref="bridge/integration"` using the connected `gemini-spark-mcp` GitHub MCP server:

- **Ref requested**: `bridge/integration`
- **Observed `bridge/integration` HEAD commit**: `9b8643c79b067f343761a2ad6469408534fe1dc7`
- **Task dispatch commit on `bridge/integration`**: `a87512a552c4e0ff966358292ffcb832cb23b36a`
- **Source commit recorded in `task.json` (`observed_source_commit`)**: `7757d1b42ebeac1522291bc2b4cfd3311d065194`
- **Files read at `ref="bridge/integration"` (`get_file_contents` blob SHA-1s + `list_commits` / `get_commit(detail="full_patch")` on `bridge/integration`)**:
  - `.wavemind/bridge/inbox/gemini-spark/vqa-w4-ringspec/a1/task.md` — git blob SHA-1 `e7a2c494cb50d175038964a5b97a276206a7d027` (commit `a87512a552c4e0ff966358292ffcb832cb23b36a`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-w4-ringspec/a1/task.json` — git blob SHA-1 `5743e5d94ad445942e27432b1d6de27c7a2975b5` (commit `a87512a552c4e0ff966358292ffcb832cb23b36a`)
  - `vadapt/rtring.py` — git blob SHA-1 `6ec5f595818325139799fcf2b0ac5d5d53c05cc5`, 13,048 bytes, 323 lines, SHA-256 `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8` (commits `3745f1dc97a5d247f81d1848d258294faf6654c8`, `b55746d813f3a3ef36fd9c9b44f758cfa6736934`)
  - `vadapt/ramws.py` — git blob SHA-1 `f121d1c7d4ac2143463095b7765c4e79fbdda6d8`, 24,400 bytes, 610 lines, SHA-256 `e85ee9a473a1dd4d416080bbbe8c3168de89ce31d526e45e6603706ec60dc0df` (commits `65a8469266c7fceef599689fbf899691cd1c88b9`, `15714b62225caec064235ff341335a378d462d8e`, `666d0198b732f089de8bfda626fb187fdca431cc`, `2612b3acd67c49234adfaa77ab2b3803d5a81cb5`)
  - `AGENTS.md` — git blob SHA-1 `203953c5cbcbe9c0e7f3da800f4aa0ccd93ac825`, 4,121 bytes, 58 lines (commits `7f7295b7616b047df751ac27f3f23479b334194b`, `6430bd9d0a7760664fedea9bcad417b811ca4c1c`, `e187af3bbff074a18caa2473731e88a0cca2499b`)
- **Rule conflict noted and resolved per SAFETY rule**: `AGENTS.md:51` states external web agents work on `web/<tool>/<task-id>`, whereas the dispatch instruction requires creating and committing to `bridge/vqa-w4-ringspec/a1` from `bridge/integration`. Followed the dispatch instruction (`bridge/vqa-w4-ringspec/a1`).

## Evidence answers

- **E0 (`request_index: 0`)**: `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8`
- **E1 (`request_index: 1`)**: `"""RT1-L1 RAM frame ring: SPSC ring of rgb24 frames in ONE file inside a RamWorkspace (STORAGE LAW).`

## Changes

- `docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md`: Created the byte-level specification of the RAM frame ring (`vadapt/rtring.py`) and RAM workspace (`vadapt/ramws.py`), covering global and slot header binary layouts with byte offsets, size/alignment formulas, step-by-step writer and reader protocols, seqlock and CRC-32 rules, `overrun`/`torn`/`gaps` counters, `tmpfs`/`ramfs` mount verification, run directory layout, lifecycle, `.lock` and `owner.json` rules, `share_with_uid`/`share_group` ACL and group sharing, block/swap/quota accounting, `keep_frames`/`sweep_kept`/`check_disk`/`status` functions, CLI subcommands, every error/warning code with `file:line` citations, and items marked `ABSENT`.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w4-ringspec/a1/report.md`: Created this builder report with source evidence, evidence answers, changes, observed test output, limitations, and `ABSENT` items.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w4-ringspec/a1/result.json`: Created single-line canonical result payload for `vqa-w4-ringspec` attempt `a1`.

## Test output observed

1. **Acceptance gate check (`[VM]`)**:
   ```text
   $ test -s docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md && echo "GATE PASS: test -s docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md (rc=$?)"
   GATE PASS: test -s docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md (rc=0)
   ```
2. **Unit test suite on reconstructed `vadapt/ramws.py` and `vadapt/rtring.py` (`[VM]`)**:
   - In the container VM (`[VM]`), `/dev/shm` is mounted with total/available size `67,108,864` bytes (64 MiB), which is below `ramws.FREE_MIN = 8 * GIB` (`8,589,934,592` bytes, `vadapt/ramws.py:22`, `vadapt/ramws.py:168-169`).
   - Running `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -t . -v` against `test_ramws.py` and `test_rt1_ring.py` unmodified inside `[VM]` ran 45 tests in 11.899s: 26 passed (`TestJanitor`, `TestKeepAndDisk`, `TestLocation`, `TestPathRelease`, `test_account_resync_and_quota`, `test_quota_hard_max`, `test_statvfs_free`, `test_over_quota_before_file`, `test_path_outside_root_refused`, `test_producer_process_120hz_consumer_60hz`) and 19 failed with `vadapt.ramws.RamError: E_RAM_QUOTA statvfs free - <n> < 8589934592` because the container's 64 MiB `/dev/shm` triggers the `FREE_MIN` (`8 GiB`) `statvfs` guard on every default `os.statvfs` `reserve()` call.

## Limitations

- The Gemini Spark MCP adapter returns only the first `TextContent` item (`successfully downloaded text file (SHA: <blob_sha1>)`) from `get_file_contents` and drops the `EmbeddedResource` body; exact file bytes were therefore reconstructed from the commit patches on `bridge/integration` via `list_commits` and `get_commit(detail="full_patch", sha=...)` and verified byte-for-byte against the Git blob SHA-1s returned by `get_file_contents(..., ref="bridge/integration")`.
- Container `[VM]` `/dev/shm` size is 64 MiB (`67,108,864` B < `FREE_MIN = 8 GiB`), preventing unmocked `os.statvfs` reservations in `[VM]`.

## ABSENT

The following items are not defined in the bound source files (`vadapt/rtring.py`, `vadapt/ramws.py`, `AGENTS.md`) at `ref="bridge/integration"` and are marked `ABSENT` in the specification:

- Field definitions for bytes `48..64` of the 64-byte global ring header (`vadapt/rtring.py:38`, `vadapt/rtring.py:43`).
- Field definitions for bytes `+20..+64` of each 64-byte slot header (`vadapt/rtring.py:39`, `vadapt/rtring.py:44-47`).
- Full file size verification (`size >= ring_bytes(slots, width, height)`) during `RingReader.__init__` (`vadapt/rtring.py:221-230` checks only `size < HDR` (`64`), `magic`, and `version`).
- Context manager methods (`__enter__`, `__exit__`) on `RingReader` (`vadapt/rtring.py:211-322`).
- Pre-window `overrun` and `gaps` accounting on the very first `RingReader.poll(latest=False)` call when `self.last == -1` and `head() >= slots` (`vadapt/rtring.py:294-297` guards the pre-window lapped loop with `if self.last >= 0 and lo > self.last + 1:`).
- Hardware CPU acquire/release fences (`stlr`/`ldar`, `dmb ish`, `AtomicU64`) in Python `vadapt/rtring.py` (`vadapt/rtring.py:16-20`).
- `# @module` and `# @anchor:` catalogue comments inside `vadapt/rtring.py` and `vadapt/ramws.py`.
