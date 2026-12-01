# Task Report: fx2-f8-j2-ramcap-lifecycle-start-stop-reap (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f4cf3965493a052afbb7b704f94e531c98b84d30`
- PROMPT-ID: `PROMPT-ID fx2-f8-j2-ramcap-lifecycle-start-stop-reap a1 e676f6f5e7cceb64`
- Bound source files read:
  - `vadapt/xfb.py`
  - `tests/test_xfb.py`
  - `docs/spec/d11_xfb_vectors.json`
  - `vadapt/ramws.py`
  - `vadapt/rtring.py`
  - `docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md`

## Evidence answers
- E0 (request_index 0): `0dad5d366e748ce02dc9cc33f19702f4476fba4f6647e0cd75ed28708fdacbb0`
- E1 (request_index 1): `def read_screen(path, tries=TORN_TRIES):`
- E2 (request_index 2): `a737817b280623ee5ba53ba950155ca92ca51abb558cbd638af75e685e81f7c3`

## Changes
- `tests/test_fx2_f8_j2_ramcap_lifecycle_start_stop_reap.py`:
  - Created new contract test file targeting D11-LIFETIME RamCapture session lifecycle (`Start`, `Stop`, `SizeBytes`, `Reap`).
  - Added guarded import for `RamCapture`.
  - Added 15 pending contract tests decorated with `@unittest.expectedFailure` and comment `# fx2-f8-d11-x11-framebuffer-ram-capture`.
  - Tested TTL and cadence configuration validations, trusted configuration slot/xid resolution, start session lifecycle, cancelled start before/after workspace creation, start first-frame validation failure, stop sealing and double stop idempotency, stop unknown identity typed error, stop preventing further publication, size bytes behavior across stop/reap, reap empty/failed/unknown/double reap tolerance, TTL expiry exactly at ttl_ms with fake clock, TTL applying to sealed sessions without inbound bridge requests, cancellation during cadence wait, session isolation, and deterministic capture_once pumping.

## Test output observed
- VM execution command: `python3 -m unittest tests.test_fx2_f8_j2_ramcap_lifecycle_start_stop_reap tests.test_xfb.TestXfb.test_vectors_file_matches`
- Output observed:
  ```
  xxxxxxxxxxxxxxx.
  ----------------------------------------------------------------------
  Ran 16 tests in 0.004s

  OK (expected failures=15)
  ```
  (Note: VM execution timing is 0.004s VM).

## Limitations
- No production code was modified (per instructions for contract test task).
- All new lifecycle contract tests are marked as expected failures until the `RamCapture` production module lands in `fx2-f8-d11-x11-framebuffer-ram-capture`.

## ABSENT
- Production implementation of `RamCapture` class/module (currently absent in `vadapt`).
