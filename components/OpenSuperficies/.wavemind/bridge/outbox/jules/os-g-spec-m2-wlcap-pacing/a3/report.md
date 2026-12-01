# Task Report: os-g-spec-m2-wlcap-pacing / a3

## Source evidence
- Git commit `7921973c89e307b785e7464ddc4036d919d9ee68` at ref `bridge/integration`.
- Bound source files read:
  - `cmd/srf-cu-wlcap/main.go`
  - `cmd/srf-cu-wlcap/main_test.go`
  - `src/cubook/capture/livedriver.go`
  - `src/cubook/capture/livedriver_test.go`
  - `src/cubook/capture/analyzer.go`
  - `src/cubook/capture/ring.go`
  - `contracts/cubook/schemas/os.cu.wlcap-start-v1.schema.json`
  - `contracts/cubook/schemas/os.cu.wlcap-receipt-v1.schema.json`
  - `contracts/cubook/schemas/os.cu.wlcap-bench-v1.schema.json`
  - `docs/CU_KNOWN_LIMITATIONS.md`

## Evidence answers
- **E0 (request_index 0)**: SHA-256 of `src/cubook/capture/livedriver.go` at ref `bridge/integration`:
  `a5893f3c5efedb49573555b7d0f7809b44315b442227ab36dce316ade2573018`
- **E1 (request_index 1)**: Line 260 of `src/cubook/capture/livedriver.go` at ref `bridge/integration`:
  `	case ModeBench: // pacing measurement only: nothing is retained, analysed, handed over or started (AW4-03)`

## Changes
- `docs/spec/M2_WLCAP_PACING_SPEC.md`: Created the comprehensive M2 capture driver and pacing specification, detailing modes, flag rules, refusals, pacer nanosecond timing, chunk directory layout, file modes, release and TTL reaper, START marker contract, READY/ANALYZED host handshake protocol, evidence receipts and schema differences, non-retention policies, replacement implementation invariants table with covering tests, and a complete refusal table with exit codes and code citations.

## Test output observed
- Command: `env -u OS_CU_TEST go test -p 5 -count=1 ./cmd/srf-cu-wlcap/ ./src/cubook/capture/...`
  Output:
  ```
  ok  	opensuperficies.local/srf/cmd/srf-cu-wlcap	0.186s
  ok  	opensuperficies.local/srf/src/cubook/capture	2.987s
  ```
  Result code: 0

- Python Citation Line Bounds Validator:
  Verified all `path:line` and `path:start-end` citations in `docs/spec/M2_WLCAP_PACING_SPEC.md` strictly fall within actual line counts of the target source files on `bridge/integration`.
  Result: 100% passed.

## Limitations
- None for the specified documentation deliverable.

## ABSENT
- None. All required specification details and invariants were established directly from bound source files.
