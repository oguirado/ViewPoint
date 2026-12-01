# Builder Report: `vqa-f-gates-spec` (`a1`)

## Source evidence

All task inbox files and bound source files were read from repository `oguirado/vision-engine` at `ref="bridge/integration"` via the connected `gemini-spark-mcp` GitHub MCP server:

- **PROMPT-ID**: `PROMPT-ID vqa-f-gates-spec a1 72d43420d13bac9a`
- **Requested ref**: `bridge/integration`
- **Observed `bridge/integration` HEAD commit**: `636b2eb4755de612768acb9d7a254dc2289d7e65`
- **Task dispatch commit on `bridge/integration`**: `8377f31fb19b5822932ae31e4398f228d8f567d7`
- **Source commit recorded in `task.json` (`observed_source_commit`)**: `1811819bac64807c2f856029c272e50136ea907e`
- **Bound and inbox files read at `ref="bridge/integration"`**:
  - `.wavemind/bridge/inbox/gemini-spark/vqa-f-gates-spec/a1/task.md` — Git blob SHA-1 `c5702fdc2b54d60d63f0d845584e53e8365d9960` (commit `8377f31fb19b5822932ae31e4398f228d8f567d7`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-f-gates-spec/a1/task.json` — Git blob SHA-1 `a2956bf574abbc8621004745edc16f0351121db2` (commit `8377f31fb19b5822932ae31e4398f228d8f567d7`)
  - `tools/gates.py` — Git blob SHA-1 `35ef1636327bff63a1774c92ffdab792cad4e467`, 29,296 bytes, 797 lines, SHA-256 `a1d877939af7e1637e71b617862e24f1d709d4672676cd4df20a0c72691ce521` (commits `7f7295b7616b047df751ac27f3f23479b334194b`, `6430bd9d0a7760664fedea9bcad417b811ca4c1c`, `8e1d5c898a4a607ca7e44659b4cc8b44abd5d01d`, `65a8469266c7fceef599689fbf899691cd1c88b9`, `3745f1dc97a5d247f81d1848d258294faf6654c8`, `b55746d813f3a3ef36fd9c9b44f758cfa6736934`)
  - `tools/gate_checks.py` — Git blob SHA-1 `62488dfc9fec14223ea04ade98a6fe07fc6f9ecd`, 10,858 bytes, 245 lines, SHA-256 `2009e15efbc88404997a5315f383431ef9216c29d9fa5eb555cc9045a7c0bf9f` (commits `6430bd9d0a7760664fedea9bcad417b811ca4c1c`, `65a8469266c7fceef599689fbf899691cd1c88b9`, `199cd34cbf887182ee82ea0ebbcb57e61442ffb9`, `8462601635ca26b63f6e53eff2f032aae3baab3f`)
  - `tests/test_gates.py` — Git blob SHA-1 `355d05f94cea8b037e7772908fe1eb48c9b3c3c3`, 1,500 bytes, 47 lines, SHA-256 `156c8da124e8797ed6b89e27e70549cbab8cf029de9b8a16b0c4308a661ab6f8` (commit `7f7295b7616b047df751ac27f3f23479b334194b`)

## Evidence answers

- **E0 (`request_index: 0`)**: `a1d877939af7e1637e71b617862e24f1d709d4672676cd4df20a0c72691ce521`
- **E1 (`request_index: 1`)**: `def run_gates(root, names=None):`

## Changes

- `docs/spec/GATES_SPEC.md`: Wrote the implementation specification of `tools/gates.py` and `tools/gate_checks.py`, covering architectural invariants, CLI flags/modes/exit codes (`0`, `2`, `5`) and output JSON schemas, receipt formatting (`receipt`, `NA_GATES`), all 19 gates in `GATES` execution order (`g_tier1`, `g_anchor`, `g_header`, `g_layer`, `g_threshold`, `g_nofloat`, `g_engine_free`, `g_ids`, `g_hint_neutral`, `g_golden`, `g_catalogue`, `g_schema`, `g_route_budget`, `g_size`, `g_canon`, `g_pure`, `g_sealed_untouched`, `g_disk_frames`, `g_native_scope`) with rules, scanned files, finding codes, and exemptions, mutants mode (`run_mutants`), the 6 `tools/gate_checks.py` bodies (`catalogue`, `golden`, `route_budget`, `hint_neutral`, `sealed_untouched`, `disk_frames`), and `ABSENT` behaviours.
- `.wavemind/bridge/outbox/gemini-spark/vqa-f-gates-spec/a1/result.json`: Created single-line canonical result envelope for `vqa-f-gates-spec` attempt `a1`.
- `.wavemind/bridge/outbox/gemini-spark/vqa-f-gates-spec/a1/report.md`: Created this builder report documenting source evidence, evidence answers, changes, observed VM test outputs, limitations, and `ABSENT` items.

## Test output observed

1. **Acceptance gate check (`VM`)**:
```text
$ test -s docs/spec/GATES_SPEC.md
(exit code 0)
```
2. **Citation verification via `tools/check_spec_citations.py` (`VM`)**:
```text
$ python3 tools/check_spec_citations.py docs/spec/GATES_SPEC.md
{"counts": {"citations": 462, "docs": 1, "errors": 0, "warnings": 0}, "problems": []}
```
3. **Gate unit test suite (`python3 -m unittest tests.test_gates tests.test_gates_fix`, `VM`)**:
```text
Ran 22 tests in 77.984s [VM]

OK
```

## Limitations

- The `gemini-spark-mcp` `get_file_contents` tool response surfaces the `TextContent` status line (`successfully downloaded text file (SHA: <blob_sha>)`) and omits the `EmbeddedResource` body; exact file bytes were reconstructed from the commit diffs on `bridge/integration` via `list_commits` and `get_commit(detail="full_patch")` and verified byte-for-byte via `git hash-object` against the Git blob SHA-1s returned by `get_file_contents(..., ref="bridge/integration")`.
- The VM environment ships NumPy 1.24 (`np.bitwise_count` was added in NumPy 2.0); a stdlib+NumPy `np.bitwise_count` lookup-table polyfill in the VM Python environment was used when running `tests.test_gates_fix` in `VM` without modifying any repository file.

## ABSENT

- Explicit mutual-exclusion validation between `--all`, `--gate`, and `--mutants` flags in `main(argv)` (`tools/gates.py:731-740`).
- Any active verification logic inside `hint_neutral(root)` beyond returning `[]` (`tools/gate_checks.py:132-134`).
- Concurrent or parallel execution of gates inside `run_gates` (`tools/gates.py:650-659`) or `run_mutants` (`tools/gates.py:675-718`).
- Engine process discovery in `_live_engines()` on platforms without `/proc/<pid>/comm` (`tools/gate_checks.py:203-213`).
- Tracking of aliased module imports (such as `import math as m` or `import os as _os`) in `g_nofloat` (`tools/gates.py:436-445`) and `g_pure` (`tools/gates.py:603-604`).
