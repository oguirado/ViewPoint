# Recover an unsettled private run

## How do I use the original receipt to recover an unsettled private run?

Answers: recover an unsettled private run, private G02 recovery, retained custody, same-run settlement, admission claim, inconsistent ledger. Read status for the original receipt, recover that receipt when status offers recovery and the authority is stopped, then verify settlement and claim release. Evidence: `docs/b5/G02_RUN.sh:5`, `docs/b5/g02_private_runtime.py:2308`, `docs/b5/g02_private_runtime.py:2310`.

### Prerequisites and receipt

Run from the root of the qualified checkout as the owner of the private stack. Set `R` to the absolute directory from the original launch's `g02_receipts.path` or the refusal's `receipts` field. Recovery requires a served and stopped authority, its original receipt and owner-controlled retained runtime. Keep the start, serving and outcome records, admission claim, lane owner, attempt and `LIVE_LINES.jsonl` together. The attempt must bind the original ledger by path, device and inode. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:119`, `docs/b5/g02_private_runtime.py:1496`, `docs/b5/g02_private_runtime.py:1887`, `docs/b5/g02_private_runtime.py:1936`, `docs/b5/g02_private_runtime.py:1948`, `docs/b5/g02_private_runtime.py:1960`.

### Read the original status

```bash
bash docs/b5/G02_RUN.sh --private --status "$R"
```

- A preflight refusal can report `settled: true`, `custody: none` and `evidence: false`. The receipt closed before desk admission.
- A served and settled receipt reports `stage: settlement_status`, `receipts`, `settled`, `unit`, `invocation_id`, `reservations`, `open_runs` and `evidence`. Expect an explicit zero for reservations and open runs [CITED] and `evidence: true` to confirm export.
- An unsettled receipt reports `G02_AUTHORITY_UNSETTLED` with `settled: false`, `reason`, `retry_after`, `retry_on` and `next_command`. Check `cause_code` when present. `custody: retained` identifies the surviving runtime. Proceed only when the original served authority is stopped and `next_command.argv` offers `--recover` for that same `R`. A status-only next command leaves recovery on hold.

Evidence: `docs/b5/g02_private_runtime.py:1630`, `docs/b5/g02_private_runtime.py:1852`, `docs/b5/g02_private_runtime.py:1859`, `docs/b5/g02_private_runtime.py:1865`, `docs/b5/g02_private_runtime.py:1873`, `docs/b5/g02_private_runtime.py:2245`.

### Settle the original run

```bash
bash docs/b5/G02_RUN.sh --private --recover "$R"
```

The runner validates the receipt before starting a service. Recovery reuses the unit name and retained authority configuration under a new service invocation. It adopts the original invocation and runs, publishes its own `READY`, and follows the original runs' scoped stop and replay commands. Keep the original authority records. Recovery adds `recovery-start.json`, `recovery-serving.json`, `recovery-outcome.json`, `recovery-desks-empty.json` and `recovery-settled.json`. Check `stage: g02_recovery` for `adopts_invocation_id` and `runs` when a recovery starts. Successful cleanup emits `stage: admission_claim` with `released: true` for the original receipt. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:119`, `docs/b5/g02_private_runtime.py:2029`, `docs/b5/g02_private_runtime.py:2050`, `docs/b5/g02_private_runtime.py:2055`, `docs/b5/g02_private_runtime.py:2063`, `docs/b5/g02_private_runtime.py:2074`.

### Verify closure

```bash
bash docs/b5/G02_RUN.sh --private --status "$R"
```

Require `settled: true`, `open_runs: 0` and `reservations: 0` [CITED], `evidence: true` and, after an adopted recovery, `recovered: true`. Join `invocation_id` to the original authority and `recovery_invocation_id` to the recovery records. Check the bound empty-scope record (`populated: 0` [CITED]), closure of the original ledger runs, and the recovery's `admission_claim` record with `released: true`. A repeated recovery on a settled receipt starts no service. Evidence: `docs/b5/g02_private_runtime.py:1855`, `docs/b5/g02_private_runtime.py:2029`, `docs/b5/g02_private_runtime.py:2074`, `docs/b5/g02_private_runtime.py:2242`, `tests/test_b5_g02_private_runtime.py:1795`.

### Refusal and next action

`G02_RECOVERY_UNBOUND` means the supplied path did not resolve to a receipt in this private stack. Recover the real path from the launch record. `G02_RECOVERY_EVIDENCE_INCONSISTENT` means the receipt or retained binding failed validation. For an inode mismatch the runner refuses before starting a service. Preserve the receipt, ledger and claim, and use the refusal's scoped `--status` command for the same receipt. If you still see `G02_AUTHORITY_UNSETTLED`, keep the custody evidence and proceed only when the emitted command's evidence conditions are met. Inspect `launcher-failure-<stage>.json`, `authority-failure-<stage>.json` or the lane's `core-failure-<stage>.json` when present. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:125`, `docs/b5/g02_private_runtime.py:1630`, `docs/b5/g02_private_runtime.py:1887`, `docs/b5/g02_private_runtime.py:1948`, `docs/b5/g02_private_runtime.py:2068`, `tests/test_b5_g02_private_runtime.py:1828`.

### Offline CI case

`test_recover_private_run` [TARGET] executes the Bash blocks from this page against a synthetic stopped authority, replacing the host service boundary. Reuse the stopped authority, owner and ledger fixture. Assert retained custody on initial status, adoption of the original invocation, closed runs, released claim, and a settled final status. Re-execute the recovery block and assert that it starts no service and leaves the existing receipt records unchanged. For the negative control, substitute a different ledger inode in the fixture and require `G02_RECOVERY_EVIDENCE_INCONSISTENT` before any service starts. Evidence: `tests/test_b5_g02_private_runtime.py:1684`, `tests/test_b5_g02_private_runtime.py:1782`, `tests/test_b5_g02_private_runtime.py:1795`, `tests/test_b5_g02_private_runtime.py:1804`, `tests/test_b5_g02_private_runtime.py:1828`.

### Live qualification and maintenance

This procedure covers private custody on candidate `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` [CITED]. Live proof requires the original authority's retained state and the actual same-run settlement, export and cleanup records. The pinned Tools `8a00cea` has a known limitation when a custodian fails after VM birth [CITED]. Steward: MAIN. Update this page in the same change as the public flags, output fields, authority boundary or recovery behavior. Evidence: `docs/b5/G02_LIVE_SCRIPT.md:119`, `docs/b5/g02_private_runtime.py:2063`, `docs/b5/g02_private_runtime.py:2310`.
