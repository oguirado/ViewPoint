# Task Report: os-g-diff-start-go-py (attempt a2)

## Task ID
`os-g-diff-start-go-py`

## Source evidence
- **Requested ref**: `bridge/integration`
- **Observed commit**: `69e3cb8db39b281a8668f7b58430a63cd1b89c65`
- **Prompt Evidence**: `PROMPT-ID os-g-diff-start-go-py a2 b9b81405c0fdda37`

## Evidence answers
- **E0 (request_index 0)**: SHA-256 of `bench/oracle/sampler.py` at `bridge/integration`:
  `fb717a27578c59e7cc57781a94d4c42b044b5592aac6a9c9792338cad8891b12`
- **E1 (request_index 1)**: Line 25 of `cmd/srf-cu-exec/wl.go` at `bridge/integration` (verbatim without line terminator):
  `	startMax       = 4096 // START is one small JSON line (W4 marker contract)`

## Changes
- `tools/diffstart/main.go`:
  - Implements `diffstart` tool (package `main`).
  - Reads a JSON array of base64-encoded START payloads from `stdin`.
  - Performs size checking (1..4096 bytes, mirroring `readStart` limits) and parses using `exec.ParseStartInfo`.
  - Outputs line-delimited JSON with `ok`, `t0_ns`, `w`, `h`, `run_nonce` when ok, or `ok: false` and `error` code (`E_SCHEMA`/`E_GATE`) when not ok.
  - Exits 0 on success, or 2 (`rc.Usage`) on bad stdin JSON array input.
- `tools/diffstart/corpus.json`:
  - Test corpus containing 34 cases covering all required scenarios: minimal valid START, valid full with w/h/nonce, t0_ns edge cases (0, negative, float, float-int, string, 1e3, huge beyond int64 max), missing schema, wrong clock, unknown extra keys, duplicate keys (`duplicate_t0_ns`, `duplicate_run_nonce`), 31/33/uppercase hex nonces, w or h bounds (0, 32768, negative, string, min/max allowed), trailing garbage, JSON array, BOM prefix, exact 4096 and 4097 byte payloads, empty payload, invalid JSON.
  - Expected verdicts (`go_ok` and `py_ok`) recorded from real code execution.
  - Non-empty `divergence_reason` provided for all cases where `go_ok != py_ok` (e.g. Go rejecting duplicate keys or int64 max overflow vs. Python, or Go checking w/h screen bounds).
- `bench/oracle/tests/test_diff_start_go_py.py`:
  - Python stdlib `unittest` test module.
  - Compiles `tools/diffstart` using `go build -p 5` into a temp directory with a 60s timeout.
  - Executes `tools/diffstart` on `corpus.json` payloads and runs `sampler.read_start` on each payload written as `START` in a temp run directory.
  - Asserts Go and Python verdicts match `corpus.json` expected verdicts.
  - Asserts every case where `go_ok != py_ok` carries a non-empty `divergence_reason`.

## Divergence Findings Listed in Corpus
1. **`t0_ns_huge_int64`**: Go `json.Unmarshal` into `int64` fails on numbers exceeding `int64` max (`2^63-1`), whereas Python handles arbitrary precision integers (`go_ok: false`, `py_ok: true`).
2. **`duplicate_t0_ns` & `duplicate_run_nonce`**: Go `json.Unmarshal` accepts duplicate keys in JSON objects (last key wins), whereas Python `sampler.read_start` uses `object_pairs_hook=_no_dup_keys` which raises `ValueError` on duplicate keys (`go_ok: true`, `py_ok: false`).
3. **`w_zero`, `h_zero`, `w_32768`, `h_32768`, `w_negative`, `h_negative`, `w_string`, `h_string`**: Go `exec.ParseStartInfo` enforces screen width and height in `1..32767` and integer type, whereas Python `sampler.read_start` does not inspect `w` or `h` fields (`go_ok: false`, `py_ok: true`).
4. **`bom_prefix`**: Go `json.Unmarshal` fails on UTF-8 BOM prefix, whereas Python `json.loads` automatically handles UTF-8 BOM when decoding bytes (`go_ok: false`, `py_ok: true`).

## Commands Run with Exit Codes
- `go build -p 5 -o /tmp/diffstart_test ./tools/diffstart` -> rc=0
- `python3 -B -m unittest bench.oracle.tests.test_diff_start_go_py bench.oracle.tests.test_sampler` -> rc=0 (Ran 20 tests in 0.567s, OK)
- `/tmp/diffstart_test <<< "invalid json"` -> rc=2 (invalid input array handling verified)

## Limitations
- None.

## ABSENT
- None.
