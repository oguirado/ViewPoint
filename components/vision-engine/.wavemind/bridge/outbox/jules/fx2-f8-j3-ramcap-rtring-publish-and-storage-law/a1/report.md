# Source evidence
Read files at ref `bridge/integration` (commit `f4cf3965493a052afbb7b704f94e531c98b84d30` / `a5c64ffddf8bb5eda9b847326805a93e730d769b`):
- vadapt/xfb.py
- tests/test_xfb.py
- docs/spec/d11_xfb_vectors.json
- vadapt/ramws.py
- vadapt/rtring.py
- docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md
- tests/test_rt1_ring.py
- tests/test_e16_raw_capture.py

# Evidence answers
E0: `0dad5d366e748ce02dc9cc33f19702f4476fba4f6647e0cd75ed28708fdacbb0`
E1: `def read_screen(path, tries=TORN_TRIES):`
E2: `a737817b280623ee5ba53ba950155ca92ca51abb558cbd638af75e685e81f7c3`

# Changes
Created `tests/test_fx2_f8_j3_ramcap_rtring_publish_and_storage_law.py`:
- Added contract tests for `D11-RAM-PUBLISH` and `D11-SOURCE-TRUST` targeting `fx2-f8-d11-x11-framebuffer-ram-capture`.
- Guarded import of `vadapt.ramcap.RamCapture` so test discovery succeeds prior to implementation landing.
- Decorated tests with `@unittest.expectedFailure` and added comment `# fx2-f8-d11-x11-framebuffer-ram-capture`.
- Implemented contract tests covering lifecycle (`Start`, `Stop`, `SizeBytes`, `Reap`), trusted resolution, publish order & retention over `/dev/shm` workspace, admission boundaries, fake clock cadence & burst prevention, negative source rejection, tearing/stability head advancement checks, write audit spy checks, and view drop before reap.

# Test output observed
Executed VM test command:
`python3 -m unittest tests.test_fx2_f8_j3_ramcap_rtring_publish_and_storage_law tests.test_xfb.TestXfb.test_vectors_file_matches`

Output (VM timing):
Ran 10 tests in 0.006s
OK (expected failures=9)

# Limitations
None. VM test execution completed cleanly with 9 expected failures and 1 vector match passing.

# ABSENT
None.
