# jq2a-m3-c1-multi-describe a1 — builder report

## Source evidence

Read the task card `.wavemind/bridge/inbox/chatgpt/jq2a-m3-c1-multi-describe/a1/task.md`, metadata `task.json`, and all five bound files by GitHub connector `fetch_file` with explicit `ref=bridge/integration`:

- `visioncore/parallel.py` (Git blob `9b48139a4e87890d52ef5b82980d547b5feecad8`)
- `visioncore/pipeline.py` (Git blob `0931cbae2ed3cb67ea3b58f8e518eb0a8bae0190`)
- `tests/test_parallel.py` (Git blob `97ad54329b21c86592e595a50d3ea8eb1b9dc666`)
- `tests/test_fx2_f7_j2_parallel_describe_many_schema_and_workers.py` (Git blob `8d09ba2673597df12e2a8c1bcdc44cf83bf965b0`)
- `tests/test_jq1_a3_parallel_worker_schema_range.py` (Git blob `35dba7cf71c19426cbcb5dfb85e08c6da8ecff06`)

Also read `visioncore/frame.py`, `visioncore/grid.py`, `visioncore/regions.py` and inspected the `vadapt` package at the same explicit ref. GitHub ref resolution reported `bridge/integration = e7bc08675995c29a68ef8b5e05eb893cf534a057`; the worker branch was created from **that actual commit**. The task card/metadata had recorded `32993e59e3a0ac21afe3319715bd26ecf4669ab3` as an earlier source commit; this drift is disclosed and not silently normalized. No reads were taken from a default branch.

## Evidence answers

- **E0 / request_index 0 — SHA-256 of `visioncore/parallel.py` at `bridge/integration`:** `56e9e2b281d4aa208b80b18d7d979da6cae049628f099bf7ab9553c4fa25a4c2`. Computed over the exact UTF-8 contents returned by the connector (7912 ASCII bytes); hash routine independently checked against the known SHA-256 of `abc`.
- **E1 / request_index 1 — exact first line, without line terminator:**

```text
# @module {"id":"vc.parallel","layer":4,"stage":"L4","owner":"ARCH","deps":["vc.errors","vc.s1","vc.topology"],"inputs":"frames,grid,workers,cpus","outputs":"TILE_DTYPE[count,N]","invariants":["integer-only","deterministic","byte-identical-to-serial"],"anti_uses":["per-engine branches","clock"],"oracle":"tests/test_parallel.py","book":"HB-VC-a0-arch"}
```

## Changes

- `vadapt/multi_describe.py`: add exact frozen public value fields; validate local sequences, shape, DPR, `FrameRef` identity/digest and owned read-only RGB; isolate history by handle incarnation plus epoch; concatenate same-stream nonoverlapping slices; run the sealed pipeline separately for independent streams with `out_dir=None` and return byte snapshots. Use bounded process-persistent thread runners and tagged, order-safe completion handling. A dead runner never triggers automatic retries.
- `tests/test_jq2a_m3_c1_multi_describe_implementation.py`: ordinary RAM-only tests of public production API versus actual serial sealed-core results, reverse completion order, same-size cross-target contamination, generation/epoch separation, split-stream histories, invalid schemas and `FrameRef` checks, input copy, worker-count parity, per-target failures and runner death. No expectedFailure or test-local implementation of the core.
- `docs/spec/jq2a_m3_c1_multi_describe.md`: API and descriptor-byte interpretation, prerequisite order, invariant reasoning, source coordinates, non-output rule and explicitly blocked integration limits.
- `.wavemind/bridge/outbox/chatgpt/jq2a-m3-c1-multi-describe/a1/report.md`: this evidence and limitations report.
- `.wavemind/bridge/outbox/chatgpt/jq2a-m3-c1-multi-describe/a1/result.json`: required one-line result manifest with the two source-evidence answers, observed commit, unchanged identity/nonce and null artifact digests.

## Test output observed

- **VM, Python 3.13 / NumPy 2.3.5**: `python3 -m py_compile vadapt/multi_describe.py tests/test_jq2a_m3_c1_multi_describe_implementation.py` — exited successfully; syntax check only, **not gate acceptance**.
- **VM, exact acceptance command**: `python3 -m unittest tests.test_jq2a_m3_c1_multi_describe_implementation` — `FAILED (errors=1)` while importing the test module: `ModuleNotFoundError: No module named 'visioncore'`. The repository dependencies were not mounted into this VM; the actual tests did **not** execute. The host/orchestrator must run the gate in the full repository environment.
- **VM, selected offline regressions attempted**: `python3 -m unittest tests.test_parallel.TestDescribeMany tests.test_fx2_f7_j2_parallel_describe_many_schema_and_workers tests.test_jq1_a3_parallel_worker_schema_range` — `FAILED (errors=3)` at import/discovery, because those repository test modules were not mounted in this VM. These are **not** observed core failures or evidence of a pass. No live display/transport fixtures were run.
- GitHub `create_file` confirmed a separate commit for each published production, test and design-note file. GitHub readback at explicit task branch matched local Git blob SHA-1 for all three files. `report.md` and `result.json` are read back separately after their writes.

## Limitations

The serial-vs-worker parity, epoch grouping, intentional runner failure and forbidden-I/O tests are written but **not executed against the sealed core in the available VM**. `pipeline.analyze` has optional S5 support; this wrapper deliberately makes the same in-memory call for all streams, never invokes its filesystem writer and never runs its internal multiprocessing worker path. No timings or resource claims were measured. The finite histories are supplied per call; the adapter does not infer unprovided historical frames from old calls. Any value returned from a failed stream carries an `E_M3_*` error rather than empty-success evidence. An external runner is injected only through its documented `.map(fn, items)` surface.

## ABSENT

- **AUSENTE** — `vadapt/window_stream_bank.py` returned GitHub 404 at `bridge/integration`; its ownership/acknowledgment gates cannot be asserted.
- **AUSENTE** — prerequisite integration gates for identity/stream custody, perception, readiness, scheduling/Godot and AX namespace/DPR fusion were not established by these bound sources. No integration dispatch is attempted and no no-op acceptance is reported. Capsule/screen shared actuation resources belong to the future scheduler/focus implementation, not this adapter.
- **AUSENTE** — executable local checkout of `visioncore` and the existing core offline regression modules. Only GitHub source reads and VM static compilation were available for this worker.
- **AUSENTE** — host acceptance result; this PR is for collection only.
