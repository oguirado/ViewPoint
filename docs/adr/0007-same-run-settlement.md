# Recover an unsettled desk against its original authority and ledger

## What must private G02 recover before releasing an unsettled desk's admission claim?

Answers: retained custody, stopped authority, original receipt, original authority, same-run recovery, invocation, owner, ledger, admission claim, settlement, idempotent recovery.

Recover against the original receipt. Bind the stopped authority's invocation, lane owner, claim and ledger to the same run. Release the claim only after settlement, evidence export and runtime cleanup are verified. Repeating recovery on a settled receipt starts no service. `docs/AGENT_CONTRACT.md:114` · `docs/AGENT_CONTRACT.md:120` · `docs/b5/g02_private_runtime.py:1924` · `docs/b5/g02_private_runtime.py:2029` · `docs/b5/g02_private_runtime.py:2068` · `tests/test_b5_g02_private_runtime.py:1795`

### Decision and rationale

Inspect the original receipt with private `--status` and use private `--recover` for a stopped authority with recoverable retained evidence. The recovery invocation adopts the original served invocation and uses each lane's original `LIVE_LINES.jsonl`, owner and attempt. It checks the ledger path, device and inode and requires the claim to name the same receipt and invocation. This preserves the only evidence that can settle the original run. An inconsistent ledger or claim is refused with `G02_RECOVERY_EVIDENCE_INCONSISTENT` before the recovery service starts. `docs/b5/G02_RUN.sh:5` · `docs/b5/g02_private_runtime.py:1899` · `docs/b5/g02_private_runtime.py:1937` · `docs/b5/g02_private_runtime.py:1950` · `docs/b5/g02_private_runtime.py:1997` · `docs/b5/g02_private_runtime.py:2039` · `docs/b5/g02_private_runtime.py:2308` · `tests/test_b5_g02_private_runtime.py:1829`

### Consequences

Require the bound desk cgroup to be empty and verify zero open runs, residual desk units, reservations and reserved KiB [CITED]. Verify evidence export and runtime cleanup before reporting claim release. A receipt that still lacks proof stays unsettled even when its reservation count is zero [CITED]. The caller checks the claim result and the final status of the original receipt. `docs/AGENT_CONTRACT.md:114` · `docs/b5/g02_private_runtime.py:2062` · `docs/b5/g02_private_runtime.py:2074` · `docs/b5/g02_private_runtime.py:2245`

### Effective pin and stewardship

Effective at `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` for private G02 CLI and MCP receipts. MAIN stewards this decision. The agent contract's same-run custody rule supplies the decision source. The runtime and tests witness the claim-release and repeat-recovery conditions. `docs/AGENT_CONTRACT.md:120` · `docs/b5/g02_private_runtime.py:2029` · `docs/b5/g02_private_runtime.py:2245` · `tests/test_b5_g02_private_runtime.py:1782` · `tests/test_b5_g02_private_runtime.py:1795`
