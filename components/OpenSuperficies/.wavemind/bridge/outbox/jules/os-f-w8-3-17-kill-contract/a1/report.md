# Task os-f-w8-3-17-kill-contract Attempt a1 Report

## Source evidence
- Observed commit: `b7b4c5ccdf73880c81402bee8b120e73ab112252` at ref `bridge/integration`
- Prompt ID: `PROMPT-ID os-f-w8-3-17-kill-contract a1 b508f41db2100e82`
- Bound source files read:
  - `src/w8seat/README.md`
  - `src/w8muse/README.md`
  - `src/w8seat/lifecycle.go`
  - `src/orchestratorbook/wal/wal.go`
  - `src/orchestratorbook/arrendador/arrendador.go`
  - `docs/design/W8_WORKER_BANK.md`

## Evidence answers
- E0 (request_index 0): `add124c78d41fbe7f89a1190c967835ec52c670a77115fac475b6c850c7d4544`
- E1 (request_index 1): `d06f796ec978ced4282aa18f73cb382cd0026478144e0d4bb18d724046f11ea7`

## Changes
- `tests/w8evidence/killcontract/__init__.py`: Added package marker for `tests/w8evidence/killcontract`.
- `tests/w8evidence/killcontract/test_killcontract.py`: Implemented reference Python models and unit tests covering:
  - Evidence requests E0 and E1 SHA-256 assertions.
  - AF_UNIX socket binding within temporary directory under `/tmp` with `w8` prefix and socket path <= 100 TARGET bytes.
  - Source-backed speech payload admission validator matching schema `os.cu.speech-act/v1`.
  - Proposed TARGET sidecar carrier with sequence ordering, quarantine on modified payload bytes, gap holding, durable contiguous application before ack, and independent STOP lane capacity.
  - Transcript fields and events lifecycle (`submit`, `wait`, `receipt`, `durable_collection`, `ack`, `purge_verification`) and unavailable dry publication handling.
  - Synthetic registration matching existing closed wave items granting no launch authority.
  - Trusted host control fencing lease authority before bounded collection and cleanup.
  - Positive controls: verified stop-to-clean flow, indeterminate recovery retaining liabilities, and independent STOP lane progression under saturated data traffic.
  - 10 Must-FAIL fixtures: stale epoch actuation, reused PID, wrong owned subtree, WAL failure allowing new grants, full data queue starving STOP, orphan process, purge omitted, local marker treated as receipt, release on revoke intent, and restored service claiming success.
- `.wavemind/bridge/outbox/jules/os-f-w8-3-17-kill-contract/a1/result.json`: Bridge result deliverable.
- `.wavemind/bridge/outbox/jules/os-f-w8-3-17-kill-contract/a1/report.md`: Deliverable report document.

## Test output observed
- Command: `python3 -B -m unittest discover -s tests/w8evidence/killcontract`
  ```
  ...................
  ----------------------------------------------------------------------
  Ran 19 tests in 0.004s

  OK
  ```
- Command: `/home/jules/.local/bin/pytest -q tests/w8evidence/killcontract`
  ```
  ...................                                                      [100%]
  19 passed in 0.06s
  ```

## Limitations
- Unit-level offline work only using in-memory fakes and fake clocks; no real host process control, Docker containers, or live kill scripts invoked.

## ABSENT
- No absent dependencies or unestablished evidence facts.
