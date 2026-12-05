# Diagnose RAM admission

## Why was desk admission refused, or why is a RAM reservation still held?

Answers: RAM admission, MemAvailable, host floor, reservation, native inventory, legacy reclaim, retained private G02 claim, incumbent provider.

Use the legacy dry-run to classify reservation records. For private G02, inspect the original receipt to identify a capacity refusal or retained custody. A private claim can survive until custody settlement and runtime cleanup are proved, even when the receipt reports no reservations. `tools/mv_ram_admission.py:108` · `docs/b5/g02_private_runtime.py:1200` · `docs/AGENT_CONTRACT.md:114`

### Prerequisites and input provenance

Run from the repository root. For legacy reservations, export `MV_RAM_ADMISSION_DIR` with the absolute path confirmed by the owning service or attachment. The CLI otherwise derives `$XDG_RUNTIME_DIR/metaviewer/ram-admission` from an absolute `XDG_RUNTIME_DIR`. The directory must belong to the invoking UID, have mode `0700` [CITED], and open without following a symlink at the directory itself. For private G02, set `R` to the absolute path of the original receipt emitted by the qualified private run. The status command checks that it resolves inside the qualified stack's receipts directory with a valid G02 receipt name. `tools/mv_ram_admission.py:110` · `tools/mv_ram_admission.py:160` · `docs/b5/g02_private_runtime.py:1838`

### Inspect legacy reservation entries

<!-- ci: test_diagnose_ram_admission -->
```bash
python3 -B tools/mv_ram_admission.py reclaim --dry-run
```

Read each JSONL object's `reservation`, `action` and `reason`. `would_remove` with `owner_dead_and_matching_native_absent` requires a safe record, a proved-dead owner PID, and proved native absence. The dry-run leaves the record in place. `keep` covers an unsafe record, a live or unverified owner, a matching native capsule, or unknown native inventory. Native checks use a local Docker endpoint, include stopped containers, and check host Xvfb and xpra processes. A legacy record without a profile requires absence across the managed program and VM container families as well as browser and holdings containers. An unreadable or unsafe directory can produce `action: refused` and `error` on stderr. A successful scan can contain only `keep` rows or have no rows. `tools/mv_ram_admission.py:43` · `tools/mv_ram_admission.py:87` · `tools/mv_ram_admission.py:120` · `tools/mv_ram_admission.py:169`

### Check private G02 admission and settlement

```bash
bash docs/b5/G02_RUN.sh --private --status "$R"
```

The private authority keeps its RAM store under its own ledger. Admission also uses a durable `.g02-admission/active.json` claim under the receipt root to exclude competing private authorities until closure is proved. Check the original refusal and the applicable fields. `docs/b5/g02_private_runtime.py:923` · `docs/b5/g02_private_runtime.py:1200`

- `CAPACITY_BELOW_FLOOR` carries `available_bytes`, `floor_bytes` and `reservation_bytes`. The reservation is the larger of the enrolled peak and configured guest memory, plus the enrolled margin, rounded up to MiB. The pinned `notepad-vm` enrollment uses 6,144 MiB guest memory and a 1 GiB margin, yielding a 7 GiB reservation [CITED]. The candidate requires `MemAvailable` to cover that reservation plus the 32 GiB host floor [CITED]. It also checks host and shared-memory safety before applying that comparison. `docs/b5/g02_private_runtime.py:35` · `docs/b5/g02_private_runtime.py:165` · `docs/b5/g02_private_runtime.py:169` · `docs/b5/g02_private_runtime.py:283` · `docs/b5/notepad-vm-memory.json:4`
- `G02_ADMISSION_ACCOUNTING_UNPROVED` can mean a retained or unreadable claim, an incumbent endpoint, or an incumbent service or socket whose quiescence could not be proved. The incumbent check requires an inactive, dead unit with no pending job or cgroup and, for services, no main PID. A retained-claim refusal can identify `unit`, `invocation_id`, `holder_receipt` and `claim`. `docs/b5/g02_private_runtime.py:175` · `docs/b5/g02_private_runtime.py:217` · `docs/b5/g02_private_runtime.py:1200` · `docs/AGENT_CONTRACT.md:113`
- For a served run, look for `settled: true`, the bound `invocation_id`, and `reservations` and `open_runs` both zero [CITED]. `evidence` reports export status. A preflight refusal can report `settled: true` with `custody: none` and `evidence: false`. `G02_AUTHORITY_UNSETTLED` reports `settled: false` and can report `custody: retained`, `runtime` and `cause_code`. `docs/b5/G02_RUN.sh:5` · `docs/b5/g02_private_runtime.py:1838` · `docs/b5/g02_private_runtime.py:2245` · `docs/b5/g02_private_runtime.py:2308` · `docs/AGENT_CONTRACT.md:114`

### Refusal and recovery

For `CAPACITY_BELOW_FLOOR` or `DESK_ADMISSION_HELD`, preserve the floor and reservations. Follow any correlated same-run stop verification if emitted. Wait for capacity or custody evidence to change before attempting admission again. For a live owner or unknown inventory, leave the legacy record in place and repeat the dry-run after obtaining a verified local inventory or owner state. For a surviving private claim, preserve the original receipt, authority and ledger and follow the receipt’s scoped `next_command` and [Recover an unsettled private run](recover-private-run.md). Confirm claim release as part of same-run recovery. `G02_RECOVERY_EVIDENCE_INCONSISTENT` requires reconciling the recorded binding before recovery can proceed. `tools/mv_ram_admission.py:126` · `docs/AGENT_CONTRACT.md:109` · `docs/AGENT_CONTRACT.md:120` · `docs/b5/g02_private_runtime.py:1633` · `docs/b5/g02_private_runtime.py:1898` · `docs/b5/g02_private_runtime.py:2029` · `docs/b5/g02_private_runtime.py:2073`

### Offline CI case

`test_diagnose_ram_admission` in the planned `tests/test_architecture_docs.py` executes the marked block against a disposable owner-private directory selected by `MV_RAM_ADMISSION_DIR`. Control the recorded PID check and native inventory at their boundaries. Require `would_remove` and identical record names and bytes after a proved-dead owner and proved native absence. The negative controls require `keep` with the same bytes when the owner remains alive or native inventory is unknown. Use the existing offline fixture seams. `tests/test_mv_ram_admission.py:24` · `tests/test_mv_ram_admission.py:41` · `tests/test_mv_ram_admission.py:48` · `tests/test_mv_ram_admission.py:55` · `tests/test_mv_ram_admission.py:131`

### Live-only qualification and stewardship

Host capacity, incumbent state and private claim settlement require evidence from the original run on the qualified host. The offline case proves the legacy CLI's dry-run decisions under controlled inputs. MAIN maintains this page. Update it in the same change as parser flags, output fields, the admission authority boundary or recovery behavior. `tools/mv_ram_admission.py:152` · `docs/b5/g02_private_runtime.py:169` · `docs/b5/g02_private_runtime.py:217` · `docs/b5/g02_private_runtime.py:2062`
