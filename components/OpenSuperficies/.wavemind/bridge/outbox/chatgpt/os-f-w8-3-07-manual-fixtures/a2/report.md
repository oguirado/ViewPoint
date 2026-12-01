# os-f-w8-3-07-manual-fixtures / a2 — builder report

## Source evidence

- Repository: `oguirado/OpenSuperficies`. Used installed GitHub connector `mcp__GitHub__fetch_file` with **explicit** `ref=bridge/integration` for `.wavemind/bridge/inbox/chatgpt/os-f-w8-3-07-manual-fixtures/a2/task.md`, `task.json`, `src/w8muse/README.md`, `src/w8muse/protocol.go`, `src/w8muse/registration.go`, `src/w8seat/receipt.go` and `docs/design/W8_WORKER_BANK.md`. Consulted frozen `contracts/worker/os.cu.worker-task.v1.schema.json` read-only for receipt field structure.
- GitHub integration ref observation via `mcp__GitHub__fetch` of `git/ref/heads/bridge/integration`: commit **`8784670c024e9869242ceb7503a02ecf221adb9e`**. The inbox task metadata names older commit `1372a80c59c8d3384c64adac49a735f6eb4bffc4`; these **differ**. Branch was explicitly created from the observed live ref commit, not the stale recorded metadata commit.
- For E0/E1, GitHub `fetch_file` returned the files as base64 at explicit `bridge/integration`. SHA-256 was computed over decoded file bytes (the SHA-256 implementation was checked with the known `abc` digest); Git blob hashes were not substituted for SHA-256.
- Source dispatch binding: `PROMPT-ID os-f-w8-3-07-manual-fixtures a2 ee6d88151fbae592`.

## Evidence answers

- **E0 (request_index 0)** `src/w8muse/README.md`: `23caeb14251be1af2178c7ccc5868ee7fc34933eb19b7630fad6418e6beb0329`.
- **E1 (request_index 1)** `src/w8muse/protocol.go`: `56aeacf14d7a8230c1c2c025c79a41d51fca683f9a3e76a71eb70cff6393711c`.

## Changes

All changes are on `bridge/os-f-w8-3-07-manual-fixtures/a2`, with explicit `branch` on each GitHub content write. None modify `main` or a sealed tree.

| File | Purpose |
|---|---|
| `tests/w8evidence/manualfixtures/builder.py` | Stdlib-only deterministic text fixture builder; synthetic task/lease/commit, closed Muse wave, pinned ordered gate and identities, fakeable in-memory admission port, schema-shaped hypothetical receipt, dry publication unavailability, expected refusals, and controlled CLI exit codes. No task gate or seat operation is executed. |
| `tests/w8evidence/manualfixtures/test_builder.py` | Pytest positive and must-FAIL checks for passive wave/objective, task-digest registration, pinned gate identity, receipt fields, absence of publication authority, deterministic text-only generation, and CLI codes. |
| `tests/w8evidence/manualfixtures/cases.json` | Checked-in text-only index of eight expected refusals/indeterminate scenarios. |
| `tests/w8evidence/manualfixtures/README.md` | Contract provenance, simulated status, seat submit → wait → receipt → durable UTF-8 collection → acknowledgement → purge verification, no invocation, exit-code mapping and reproducible offline commands. |
| `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-07-manual-fixtures/a2/report.md` | This evidence, observed tests, changes and limitations. |
| `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-07-manual-fixtures/a2/result.json` | Canonical collector envelope and evidence request answers. |

## Test output observed

Local, unit-level test run on the **identical `builder.py`, `test_builder.py` and `cases.json` contents** subsequently written to GitHub:

```text
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -m pytest -q -p no:cacheprovider tests/w8evidence/manualfixtures
.....................                                                    [100%]
21 passed in 0.09s
```

Positive checks: closed wave with optional text `patch_path`; in-memory registered task/attempt/lease plus canonical task digest; ordered stdlib-only gate argv as **data**; synthetic successful receipt projection with code/artifact identities, read-only cache, text extract and simulated verified cleanup; worker exit code 0 independent of dry publication rc 4; CLI rc 0 after deterministic UTF-8 readback; input rc 2 and simulated file-write failure rc 3.

Expected **must-FAIL**, all observed in model tests (never launched):
- unknown launch key, bind, env-file and socket request → rc 5 `REFUSED`;
- unknown Muse wave key and unregistered id → rc 2 `REFUSED`;
- missing cache manifest → rc 4 `REFUSED`, no egress fallback;
- seat down → local rc 6 `EN_DUDA`, **no fabricated worker receipt**.

Every must-FAIL outcome has `authorized=false`, `publisher_called=false`, `receipt=null`. No success can result from these cases. The synthetic positive model returns *eligible-only*, with no authorization or receipt.

## Limitations

- **Fixture only:** no Docker, sudo, network, X11, socket binding, model client, command execution, real receipt, credential, token, binary, or frame is used. Fake pin digests, commit, timestamps, CPU/time/resource quantities and cleanup/host observations are **SYNTHETIC/TARGET**, not live measurements; real host measurements and approvals remain **AUSENTE**.
- Python fake `Port` is a narrow local unit-test model, **not** an invented production seat or `launch_spec` API. Python fixture output cannot authorize a real run, publish a bridge result, or supply host authority through objective text.
- The merged Muse README states dry results have `bridge_result:null` and no publication. Live encoding for a non-`os-capsule` surface is unavailable; no `os-capsule` authorization is invented.
- The orchestrator's exact acceptance command with CPU affinity was **not** run here; this report records only the local pytest run above. No conductor-side acceptance, actual receipt schema validation, or live containment proof is asserted.
- Source metadata's recorded commit disagrees with the observed integration tip, as disclosed above.

## ABSENT

Real registered first-task grant/lease, live image/runner/cache/profile digests, operator approval, host probes, actual artifact extraction, publisher authorization, production execution/cleanup and acceptance evidence are **AUSENTE**. All synthetic receipt and output projections are passive data.
