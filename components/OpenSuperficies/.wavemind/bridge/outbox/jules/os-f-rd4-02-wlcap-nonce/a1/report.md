# Report for os-f-rd4-02-wlcap-nonce (attempt a1)

## Source evidence
Read source from repository `oguirado/OpenSuperficies` at ref `bridge/integration`, commit `cdc8fd910cc2ca766779b629afb99cd85f8946d0`.
PROMPT-ID line: `PROMPT-ID os-f-rd4-02-wlcap-nonce a1 840342f920f05b42`

Bound files read:
- `cmd/srf-cu-wlcap/main.go`
- `cmd/srf-cu-wlcap/main_fx1_test.go`
- `src/cubook/capture/analyzer.go`
- `src/cubook/capture/livedriver.go`

## Evidence answers
- **E0 (request_index 0)**: SHA-256 of `cmd/srf-cu-wlcap/main.go`:
  `92d283a0567629b6b4a3a832a1d6c62c711ea1d7c99b40f5acdc1d57ab85e6b9`
- **E1 (request_index 1)**: Line 195 of `cmd/srf-cu-wlcap/main.go`:
  `		cfg.Hook = (&capture.HostAnalyzer{W: W, H: H, RunNonce: cfg.RunNonce, Wait: time.Duration(*waitMs) * time.Millisecond}).Hook()`

## Changes
- `cmd/srf-cu-wlcap/main_rd4_test.go`: Added `TestWlcapHostAnalyzerGetsStartNonce` to test that `HostAnalyzer` receives and propagates the `START` `run_nonce` in `READY` markers and that host `ANALYZED` echoes it.
- `.wavemind/bridge/outbox/jules/os-f-rd4-02-wlcap-nonce/a1/result.json`: Bridge result metadata.
- `.wavemind/bridge/outbox/jules/os-f-rd4-02-wlcap-nonce/a1/report.md`: Task execution report.

## Test output observed

### Unmutated (passing test)
Command run: `env -u OS_CU_TEST go test -p 5 -count=1 ./cmd/srf-cu-wlcap/`
Return code: `0`
Output:
```
ok  	opensuperficies.local/srf/cmd/srf-cu-wlcap	0.185s
```

Verbose run: `env -u OS_CU_TEST go test -p 5 -count=1 -v ./cmd/srf-cu-wlcap/ -run TestWlcapHostAnalyzerGetsStartNonce`
Return code: `0`
Output:
```
=== RUN   TestWlcapHostAnalyzerGetsStartNonce
--- PASS: TestWlcapHostAnalyzerGetsStartNonce (0.17s)
PASS
ok  	opensuperficies.local/srf/cmd/srf-cu-wlcap	0.178s
```
VM timing label: VM execution (~0.18s).

### Mutated (failing test)
Mutant applied to `cmd/srf-cu-wlcap/main.go` line 195 (`RunNonce: cfg.RunNonce` changed to `RunNonce: ""`):
Command run: `env -u OS_CU_TEST go test -p 5 -count=1 ./cmd/srf-cu-wlcap/`
Return code: `1`
Output:
```
--- FAIL: TestWlcapHostAnalyzerGetsStartNonce (5.17s)
    main_rd4_test.go:147: host player error: READY run_nonce=%!q(<nil>) (ok=false), want "0123456789abcdef0123456789abcdef"
FAIL
FAIL	opensuperficies.local/srf/cmd/srf-cu-wlcap	5.184s
FAIL
```
VM timing label: VM execution (~5.18s due to wait timeout).

## Limitations
None.

## ABSENT
Nothing.
