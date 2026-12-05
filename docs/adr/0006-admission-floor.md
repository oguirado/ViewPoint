# Reserve measured capacity before starting a desk

## How can a small VM peak still lead to an admission refusal?

Answers: measured RAM reservation, guest memory, host floor, MemAvailable, notepad-vm, CAPACITY_BELOW_FLOOR, DESK_ADMISSION_HELD, G02_ADMISSION_ACCOUNTING_UNPROVED.

The desk can refuse admission when the VM peak is low because the configured guest memory and margin still count against the host floor. Reserve the larger of measured peak and configured guest memory, add the enrolled margin, and round up to a whole MiB. The `notepad-vm` enrollment sets guest memory to 6,144 MiB and adds a 1 GiB margin, so the reservation is 7 GiB [CITED]. The private capacity check returns `CAPACITY_BELOW_FLOOR` with `available_bytes`, `floor_bytes` and `reservation_bytes` when `MemAvailable` cannot cover both floor and reservation. `docs/b5/notepad-vm-memory.json:4` · `docs/b5/g02_private_runtime.py:283` · `docs/b5/g02_private_runtime.py:169`

### Decision and rationale

Use the qualified enrollment before starting the desk. A measured peak can fall below the configured guest memory. Charging the higher value with margin protects capacity the guest can still use. At this pin the private G02 floor is 32 GiB [CITED]. The admission check reconciles the incumbent and measures capacity under the admission lock before writing the claim. `docs/b5/g02_private_runtime.py:35` · `docs/b5/g02_private_runtime.py:271` · `docs/b5/g02_private_runtime.py:283` · `docs/b5/g02_private_runtime.py:1200` · `docs/b5/g02_private_runtime.py:1229`

### Consequences

Keep the reservation charged and preserve any admission claim while custody is unresolved. Surface `CAPACITY_BELOW_FLOOR` and `DESK_ADMISSION_HELD` as documented VM-open refusals. The private G02 admission gate reports `G02_ADMISSION_ACCOUNTING_UNPROVED` for an unreconciled claim or unverified incumbent. Keep the floor and reservation intact on refusal. Cross-host queue and resize decisions require a separate RFC. `docs/AGENT_CONTRACT.md:109` · `docs/AGENT_CONTRACT.md:113` · `docs/AGENT_CONTRACT.md:120` · `docs/b5/g02_private_runtime.py:1224`

### Effective pin and stewardship

Effective at `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` for the private G02 `notepad-vm` enrollment and capacity predicate. MAIN stewards this decision. The desk agent contract supplies the refusal policy, and the pinned enrollment and runtime supply the reservation and host threshold. `docs/AGENT_CONTRACT.md:109` · `docs/b5/notepad-vm-memory.json:4` · `docs/b5/g02_private_runtime.py:169` · `docs/b5/g02_private_runtime.py:283`
