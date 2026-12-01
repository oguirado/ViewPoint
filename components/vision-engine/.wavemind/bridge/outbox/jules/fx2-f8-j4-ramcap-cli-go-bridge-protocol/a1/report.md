# Report for task fx2-f8-j4-ramcap-cli-go-bridge-protocol (attempt a1)

## Source evidence
- PROMPT-ID line: `PROMPT-ID fx2-f8-j4-ramcap-cli-go-bridge-protocol a1 ca1c75f83a21f6e1`
- Nonce: `ca1c75f83a21f6e1`
- Read source files at ref `bridge/integration` at commit `181787c24132f33bbd595bf048f217e5511c31da`:
  - `vadapt/xfb.py`
  - `tests/test_xfb.py`
  - `docs/spec/d11_xfb_vectors.json`
  - `vadapt/ramws.py`
  - `vadapt/rtring.py`
  - `docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md`

## Evidence answers
- **E0** (request_index 0): `0dad5d366e748ce02dc9cc33f19702f4476fba4f6647e0cd75ed28708fdacbb0`
- **E1** (request_index 1): `def read_screen(path, tries=TORN_TRIES):`
- **E2** (request_index 2): `a737817b280623ee5ba53ba950155ca92ca51abb558cbd638af75e685e81f7c3`

## Changes
- `tests/test_fx2_f8_j4_ramcap_cli_go_bridge_protocol.py`:
  Created test suite implementing unit tests for the Python CLI contracts for `fx2-f8-d11-x11-framebuffer-ram-capture`.
  - Added 3 healthy control tests verifying legacy `vadapt.xfb` `read` subcommand behavior (successful XWD stdout output, corrupt XWD error response with exit code 5, and usage error with exit code 2).
  - Added 11 unit tests decorated with `@unittest.expectedFailure` for proposed CLI contracts not yet present in `vadapt.xfb`:
    - Repeated option rejection prior to source access.
    - Exact `fbread` stdout stream output.
    - Typed failures without partial stdout frame data.
    - `serve` request field verification.
    - `serve` duplicate JSON key rejection.
    - `serve` invalid integer domain rejection.
    - `serve` unknown session ID and operation errors.
    - `serve` malformed JSON line recovery.
    - `serve` max control line bytes limit admission, over-limit rejection, and line recovery using explicit configured `--max-control-line-bytes`.
    - `serve` session cancellation and EOF cleanup.
    - `serve` stable response bytes with deterministic response IDs.
  - Used offline RAM fixtures via `/dev/shm` temporary files and in-process stream patching without persistent frame files or network services.

- Deliverables:
  - `.wavemind/bridge/outbox/jules/fx2-f8-j4-ramcap-cli-go-bridge-protocol/a1/result.json`
  - `.wavemind/bridge/outbox/jules/fx2-f8-j4-ramcap-cli-go-bridge-protocol/a1/report.md`

## Test output observed
- Command executed in VM:
  `python3 -m unittest tests.test_fx2_f8_j4_ramcap_cli_go_bridge_protocol tests.test_xfb.TestXfb.test_vectors_file_matches`
- Output:
  ```text
  Ran 15 tests in 0.010s (VM timing)
  OK (expected failures=11)
  ```

## Limitations
- Tests verify Python contracts in-process for `fx2-f8-d11-x11-framebuffer-ram-capture` and do not serve as proof of Go binary integration.

## ABSENT
- None.
