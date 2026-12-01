# Task Report: vqa-w2-gm-v2-port-oracle / attempt a1

## Source evidence
- Observed commit: `05f98d8426c99470ee7af941ae3020c0f0d74d95` at ref `bridge/integration`
- Evidence binding: `PROMPT-ID vqa-w2-gm-v2-port-oracle a1 2118a5a835efa055; read commit 05f98d8426c99470ee7af941ae3020c0f0d74d95 at ref bridge/integration`

## Evidence answers
- E0 (request_index 0): `ab3760f10e0e1a34a4b767f4f3ab739983295aa9006954b5f43ba80f5ac89538`
- E1 (request_index 1): `BIN_ENV = os.environ.get("VQA_K_GM_PROTO_BIN")`

## Changes
- `eval/v2x/gm_v2_oracle.py`: Test oracle and conformance harness for `rust/vqa_k_gm_v2`. Implements `conformance_cases` (7 card cases + 64 SplitMix64 RAM cases), `expected` (canonical reference outputs), `encode_request` and `decode_response` (IPC binary framing for ops 1, 2, 0 per `rust/vqa_k_gm_proto/README.md`), `check_binary` (streams conformance cases over standard I/O pipe and verifies bit-exact matches), and `digest` (sha256 of canonical JSON outputs).
- `tests/test_v2x_gm_v2_oracle.py`: Comprehensive test suite verifying determinism of conformance cases, binary encoding/decoding round-trips, hand-computed request byte verification against literal constant, `check_binary` against good and mutant fake binaries, stability of `digest`, and strict integer/boolean type constraints.
- `.wavemind/bridge/outbox/jules/vqa-w2-gm-v2-port-oracle/a1/result.json`: Task execution result metadata.
- `.wavemind/bridge/outbox/jules/vqa-w2-gm-v2-port-oracle/a1/report.md`: Task execution report.

## Test output observed
```
python3 -m unittest tests.test_v2x_gm_v2_oracle
......
----------------------------------------------------------------------
Ran 6 tests in 13.616s

OK
```

## Limitations
- VM timing is labeled VM.
- Binary check is executed via IPC pipes when binary runner is provided.

## ABSENT
- None.
