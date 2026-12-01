# JQ2A M3 C1 — multi-describe attempt a2

## Source evidence

- Used the connected GitHub API with an explicit `ref=bridge/integration` for `.wavemind/bridge/inbox/chatgpt/jq2a-m3-c1-multi-describe/a2/task.md`, `task.json`, and every bound source: `visioncore/parallel.py`, `visioncore/pipeline.py`, `tests/test_parallel.py`, `tests/test_fx2_f7_j2_parallel_describe_many_schema_and_workers.py`, `tests/test_jq1_a3_parallel_worker_schema_range.py`.
- Resolved `refs/heads/bridge/integration` via GitHub's ref API to commit `f998fb90cec9b51b2d83991f1843e7d8773607eb`, and created `bridge/jq2a-m3-c1-multi-describe/a2` from precisely that commit. The task card's older pinned commit is `f6a68f37e7246df67d8495adb4dfd1f2c9abf1bb`; it was not assumed to be the current ref head.
- Read `vadapt/multi_describe.py`, `tests/test_jq2a_m3_c1_multi_describe_implementation.py` and `docs/spec/jq2a_m3_c1_multi_describe.md` from the explicit ref before modifications; read back the changed test and design note from the new branch after their confirmed commits.
- Also verified `visioncore/gop.py` requires globally strictly increasing `frame_nums` (`encode_run`), and `vadapt/window_stream_bank.py` now exists on this source ref. Presence of a source file is not integration gate evidence.
- For E0, computed SHA-256 of all 7,912 returned ASCII bytes of `visioncore/parallel.py` with a local SHA-256 implementation cross-checked against the standard `abc` digest. The line-1 answer was read verbatim from the same explicit-ref response.

## Evidence answers

- E0 (request_index 0; SHA-256 of `visioncore/parallel.py`): `56e9e2b281d4aa208b80b18d7d979da6cae049628f099bf7ab9553c4fa25a4c2`
- E1 (request_index 1; verbatim first line, no line terminator):

```text
# @module {"id":"vc.parallel","layer":4,"stage":"L4","owner":"ARCH","deps":["vc.errors","vc.s1","vc.topology"],"inputs":"frames,grid,workers,cpus","outputs":"TILE_DTYPE[count,N]","invariants":["integer-only","deterministic","byte-identical-to-serial"],"anti_uses":["per-engine branches","clock"],"oracle":"tests/test_parallel.py","book":"HB-VC-a0-arch"}
```

## Changes

- `tests/test_jq2a_m3_c1_multi_describe_implementation.py`: In `test_m3_5_same_dimensions_never_share_unrelated_predecessor`, the contaminated-history oracle now uses A's synthetic prefix `(7, 8, 9)` followed by B's original `(10, 11, 12)`. The sealed-core strict increasing-frame-number requirement is respected without altering B's frame identity. The original foreign-predecessor inequality assertion is unchanged. Commit `cded05f0a62a4d6d39fc13c16a6bc3b11da07c94`.
- `docs/spec/jq2a_m3_c1_multi_describe.md`: Explained the repaired S5-compatible oracle, updated the observed source head, and corrected the stale claim that the stream bank was absent. Commit `3d730396d8752a0627d8fed8c9281a9fcb4a90a7`.
- `vadapt/multi_describe.py` was deliberately not changed. Its production validator and all serial-byte/identity comparisons remain intact.
- Delivery-only files: this report and `result.json` in the exclusive outbox.

## Test output observed

- VM command: `python3 -m unittest tests.test_jq2a_m3_c1_multi_describe_implementation`. **Exit 1**, import error before test collection: `ModuleNotFoundError: No module named 'tests'`. The ChatGPT VM has no checkout of the private repository under its Python path; this is not evidence that an application test failed or passed.
- VM command: `python3 -m unittest tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers tests.test_jq1_a3_parallel_worker_schema_range`. **Exit 1**, same missing-`tests` import errors before collection.
- Standalone VM numeric fixture check: `combined_nums == (7, 8, 9, 10, 11, 12)`, strict monotonicity true, and B's suffix equals `(10, 11, 12)`: **PASS**. This is only a numerical fixture check, not sealed-core test evidence.
- Did not execute all of `tests/test_parallel.py`: it includes disk-writing and process-affinity fixtures outside this task's RAM-only test conditions.
- No passing GitHub Actions run was observed for this task branch. The acceptance gate remains for the external verifier.

## Limitations

- The requested complete unit-test suite and existing core offline regressions could not execute in this VM without the private repository checkout and module dependencies. No acceptance or performance claim is made.
- The present stream bank does not independently establish ownership/perception, readiness, scheduling, Godot, focus, AX namespace/DPR fusion, or end-to-end dispatch requirements; this isolated test fixture correction does not override those prerequisites.
- The submitted branch is a proposal for review, not a claim of merged integration or accepted gate.

## ABSENT

- Verified full VM pass of G M3 1 / G M3 5: **AUSENTE** (import blocked).
- Verified prerequisite integration dispatch gates: **AUSENTE** (not established by this task).
- Host verification result and any live-system measurements: **AUSENTE**.
