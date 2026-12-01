# Report: os-f-cubook-wlcap-mcp-ext1 / attempt a1

## Source evidence
- Repository ref: `bridge/integration`
- Observed commit: `cdc8fd910cc2ca766779b629afb99cd85f8946d0`
- Evidence: PROMPT-ID os-f-cubook-wlcap-mcp-ext1 a1 5265eb9ae2c790a1; read from git commit `cdc8fd910cc2ca766779b629afb99cd85f8946d0` at ref `bridge/integration`.

## Evidence answers
- **E0 (request_index 0)**: `92d283a0567629b6b4a3a832a1d6c62c711ea1d7c99b40f5acdc1d57ab85e6b9`
- **E1 (request_index 1)**: `\tcase ModeBench: // pacing measurement only: nothing is retained, analysed, handed over or started (AW4-03)`

## Changes
Added 6 new conformance cases under `contracts/cubook/fixtures/` and a new test module `contracts/cubook/tests/test_conformance_ext_wlcap_mcp.py`:

1. `contracts/cubook/fixtures/wlcap/bench_keep_rc2/`:
   - `argv.json`, `env.json`, `expected_rc`, `expected_stdout`, `meta.json`
   - Tests `wlcap --mode bench --keep` which is refused with process exit code 2 (`keep_not_allowed_bench`).

2. `contracts/cubook/fixtures/wlcap/bench_analyze_host_rc2/`:
   - `argv.json`, `env.json`, `expected_rc`, `expected_stdout`, `meta.json`
   - Tests `wlcap --mode bench --analyze host` which is refused with process exit code 2 (`analyze_not_allowed_bench`).

3. `contracts/cubook/fixtures/wlcap/analyze_wait_zero_rc2/`:
   - `argv.json`, `env.json`, `expected_rc`, `expected_stdout`, `meta.json`
   - Tests `wlcap --analyze-wait-ms 0` out of range refused with process exit code 2 (`analyze_wait`).

4. `contracts/cubook/fixtures/wlcap/xshm_unavailable_rc5/`:
   - `argv.json`, `env.json`, `expected_rc`, `expected_stdout`, `meta.json`
   - Tests `wlcap --src xshm` on fake fb, which returns exit code 5 (`xshm_unavailable` per KL-22). Retained as it is fully hermetic and requires no real X server.

5. `contracts/cubook/fixtures/mcp/tools_call_unknown/`:
   - `argv.json`, `env.json`, `expected_rc`, `expected_stdout`, `meta.json`, `stdin`, `files/registry.json`
   - Tests MCP `tools/call` for an unknown tool name (`unknown_tool_name`). Handled in-band with process returncode 0 and JSON-RPC error response carrying `E_SCHEMA`.

6. `contracts/cubook/fixtures/mcp/jsonrpc_bad_line/`:
   - `argv.json`, `env.json`, `expected_rc`, `expected_stdout`, `meta.json`, `stdin`, `files/registry.json`
   - Tests MCP parsing an invalid JSON-RPC line (`{bad json line`). Handled in-band with process returncode 0 and JSON-RPC error response (`parse error`, code `-32700`).

7. `contracts/cubook/tests/test_conformance_ext_wlcap_mcp.py`:
   - Test module verifying that all 6 new case fixture directories exist and contain required files, and that running `contracts/cubook/run_conformance.py` on fresh Go builds for `wlcap` and `mcp` passes cleanly.

## Test output observed
- `python3 -B -m unittest discover -s contracts/cubook/tests -t . -p test_conformance_ext_wlcap_mcp.py` -> `rc 0` (2 tests OK).
- `python3 -B contracts/cubook/run_conformance.py --bin-dir build/cubook_conf/bin` -> `rc 0` (46 cases passed).
- `python3 -B -m unittest discover -s contracts/cubook/tests -t .` -> `rc 0` (All 17 tests passed when `jsonschema` installed and binaries present).

## Limitations
- VM timing labeled as VM, never MEASURED.
- No frames or screenshots written to disk.
- Standard library used for all test extensions.

## ABSENT
- None. All requested files and evidence items were found and verified.
