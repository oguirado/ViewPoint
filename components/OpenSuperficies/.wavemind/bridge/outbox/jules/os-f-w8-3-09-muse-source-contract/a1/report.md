# Task Report: os-f-w8-3-09-muse-source-contract (Attempt a1)

## Source evidence
Read files at ref `bridge/integration` (observed commit `1c654623a0bb45f7c84c74619d983603b9116659` / local tip `69f02c5b0745eac7d14ddf54f78ee702fe45502d`):
- `src/w8muse/README.md`
- `src/w8muse/protocol.go`
- `src/w8muse/registration.go`
- `src/workerbridge/codec.go`
- `docs/design/W8_WORKER_BANK.md`

## Evidence answers
- E0 (request_index 0): `d06f796ec978ced4282aa18f73cb382cd0026478144e0d4bb18d724046f11ea7`
- E1 (request_index 1): `1f4e3bbee6462ffb9b115b6b68e4fdd2d899db9372efb0a031680abf17a38fd1`

## Changes
- `tests/w8evidence/musesourcecontract/test_musesource_contract.py`: Created unit/contract test suite for the task-source to Muse adapter boundary.
  - Implemented queue line and batch parsing rules (TAB separated: id, absolute brief path, output path).
  - Enforced bounded count, bounded bytes, unique registered IDs, and wave open status checks.
  - Enforced brief safety validation (disallowing shell selection, authority grant, seat bypass, and guest inference).
  - Enforced item output payload structure (disallowing extra unknown fields and header size exceeding MaxHeader = 1048576 bytes).
  - Tested seat state handling where closed/unavailable seats yield EN_DUDA (exit code 6) without auto-retry.
  - Tested prohibition of second submit attempts after uncertainty.
  - Tested AF_UNIX socket path constraints under temporary directories (prefix `w8` in `/tmp`, asserting path length <= 100 bytes).
  - Asserted `LIVE_ADAPTER_PARITY = "AUSENTE"`.
- `.wavemind/bridge/outbox/jules/os-f-w8-3-09-muse-source-contract/a1/result.json`: Bridge result payload containing evidence answers, source binding, and artifacts.
- `.wavemind/bridge/outbox/jules/os-f-w8-3-09-muse-source-contract/a1/report.md`: Detailed task report.

## Test output observed
```text
============================= test session starts ==============================
platform linux -- Python 3.12.13, pytest-9.1.1, pluggy-1.7.0
rootdir: /app
collected 18 items

tests/w8evidence/musesourcecontract/test_musesource_contract.py ................... [100%]

============================== 18 passed in 0.05s ==============================
```

## Limitations
- Work is bounded offline unit-level testing. No live Muse seat executable or Docker daemon was invoked or executed.
- Live adapter parity remains AUSENTE until the owner runs these vectors against the merged `musesource` package.

## ABSENT
- Live `musesource` adapter package implementation (unmerged reserved dependency).
