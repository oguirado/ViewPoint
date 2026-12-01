# Report for os-g-diff-wl-act-go-py / attempt a1

## Source evidence
Read repository source at commit `c903311459dbefd32790f262377408ad4ea326b4` (ref `bridge/integration`).

## Evidence answers
- E0 (request_index 0): `22e183cd2a17cef9faa00057bb4bd5230c7744fd3db15d128c2c338980537f40`
- E1 (request_index 1): `def plan_events(it):`

## Changes
- `bench/wl/tests/test_diff_go_act.py`: Added Go vs Python differential unit test for the WL actuator plan.
  - Implements `setUpClass` which builds `cmd/srf-cu-exec` using `go build -p 5 -o` into a tempdir.
  - For every item in `bench/wl/prereg_wl_v2.json` and `bench/wl/prereg_wl_v3.json`, runs `srf-cu-exec run` with `--mock` and `--start-wait-ms 2000`, verifies rc 0, compares Go event list against `plan_events`, and compares `labels_from_act` geometry against `labels_for`.
  - Builds 6 mutated manifests in memory (scroll with dy 0, move without dt_ms, type with two chars, decreasing t_ms, off-screen at_px, unknown op) and verifies both Python `check_manifest` raises `WLError` and Go `srf-cu-exec` returns rc 2 or 5.

## Test output observed
- `python3 -B -m unittest bench.wl.tests.test_diff_go_act bench.wl.tests.test_labels_v2 bench.wl.tests.test_labels_v3`:
  Ran 18 tests in 51.775s (rc=0)
- `env -u OS_CU_TEST go test -p 5 -count=1 ./cmd/srf-cu-wlcap/`:
  ok opensuperficies.local/srf/cmd/srf-cu-wlcap 0.183s (rc=0)
- `env -u OS_CU_TEST go test -p 5 -count=1 ./src/cubook/exec/ -run TestV3`:
  ok opensuperficies.local/srf/src/cubook/exec 0.012s (rc=0)

## VM wall time
- Total test runtime in VM: ~52 s.

## Limitations
None.

## ABSENT
None.
