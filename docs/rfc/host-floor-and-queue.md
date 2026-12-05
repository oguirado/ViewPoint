# How should admission scale from the DGX to an ordinary desktop?

## Why would a desk queue or refuse on the ProDesk?

Answers: The private candidate requires the qualified profile reservation plus a fixed host floor. OS-2 and F3 propose a per-host floor, architecture-specific enrollment and a visible admission queue. Missing capacity evidence must refuse before grant. `docs/b5/g02_private_runtime.py:35` · `docs/b5/g02_private_runtime.py:169` · `docs/b5/g02_private_runtime.py:283`

**Status** · `DRAFT`

**Proposed sponsoring steward** · MAIN.

**Affected fronts** · MAIN, `vp-direct`, UI and Medicion.

## Current behavior at the candidate

At `5a1e9b271265ff207ee3601c6547a4ec20a6af3e`, private G02 checks host memory and shared memory first. With a reservation, it then requires `MemAvailable >= FLOOR + reservation`. `FLOOR` is 32 GiB [CITED]. Unreadable or missing `MemAvailable` raises `G02_HOST_LIMIT`. Insufficient memory at the reservation check raises `CAPACITY_BELOW_FLOOR` with `available_bytes`, `floor_bytes` and `reservation_bytes`. The candidate's capacity predicate is in the private runtime. The adapter location discussed in OS-2 dispatches Core requests. `docs/b5/g02_private_runtime.py:35` · `docs/b5/g02_private_runtime.py:152` · `docs/b5/g02_private_runtime.py:169` · `components/vp-direct/control/adapters_core/__init__.py:720`

The qualified `notepad-vm` enrollment sets 6,144 MiB of guest memory and a 1 GiB margin [CITED]. The runtime takes the larger of measured peak and configured guest memory, adds that margin and rounds up to MiB. The result is 7 GiB (7,516,192,768 bytes) [CITED]. The historical 3 GiB sizing figure [CITED] is a design input for a different enrollment. The runtime verifies the enrollment against its pin and refuses invalid evidence with `DESK_PROFILE_UNQUALIFIED`. `docs/b5/notepad-vm-memory.json:4` · `docs/b5/notepad-vm-memory.json:7` · `docs/b5/g02_private_runtime.py:264` · `docs/b5/g02_private_runtime.py:283`

The private authority serializes claims and reconciles the incumbent before recording a new claim. Unknown or still-held accounting can return `G02_ADMISSION_ACCOUNTING_UNPROVED`. The contract describes `CAPACITY_BELOW_FLOOR` and `DESK_ADMISSION_HELD` as admission refusals with same-run reconciliation when required. An unsettled claim remains held until cleanup and release are proved. The visible cross-provider queue below is a proposal. `docs/b5/g02_private_runtime.py:1200` · `docs/b5/g02_private_runtime.py:1229` · `docs/AGENT_CONTRACT.md:109` · `docs/AGENT_CONTRACT.md:113` · `docs/AGENT_CONTRACT.md:114`

## Alternatives

| Alternative | Consequence |
|---|---|
| Keep the fixed floor and existing refusal path. | Preserves the candidate policy. A host whose total RAM is below the floor cannot qualify desk admission under it. |
| Set a host-specific floor through an enrolled policy and retain direct refusals. | Allows qualification by host class. The UI would still rely on a new authorized attempt after capacity changes. |
| Adopt the OS-2/F3 derived floor, qualified profile reservations and an authority-managed queue [TARGET]. | Gives operators visible wait state and serializes competing requests under the same policy. Requires fresh host evidence and queue migration rules. |

`docs/b5/g02_private_runtime.py:169` · `docs/b5/g02_private_runtime.py:1200` · `docs/AGENT_CONTRACT.md:109`

## Proposed policy, queue and compatibility

- Evaluate the pinned floor policy from fresh host `MemTotal` and `MemAvailable`. F3 proposes rounding a third of total RAM up to the nearest 256 MiB and bounding it between 2 GiB and 32 GiB [TARGET]. Swap provides no headroom. Admit only if the resulting floor fits the host and available memory after the request and all outstanding commitments still covers it. Reconcile charged resident memory with outstanding reservations to avoid counting the same bytes twice. Refuse on missing or inconsistent host samples, enrollment or incumbent accounting. A lower override must refuse. `docs/b5/g02_private_runtime.py:152` · `docs/b5/g02_private_runtime.py:169` · `docs/b5/g02_private_runtime.py:1229`
- Enroll each profile and architecture against pinned image, closure, runtime, configuration and guardian evidence. Record the declared hard cap, the qualification status and the measurement provenance. Medicion derives peaks from sealed runs. Any proposed lower cap, including the F3 provisional 3 GiB [TARGET], needs a guest configuration and overhead that fit the cap and a qualified scope. Preserve the candidate guest-memory lower bound until a reviewed enrollment replaces it. An explicit, qualified declared cap may be reviewed as an alternative to measured enrollment. An absent enrollment supplies no capacity evidence. `docs/b5/g02_private_runtime.py:264` · `docs/b5/g02_private_runtime.py:283` · `docs/b5/notepad-vm-memory.json:6`
- Enqueue eligible requests in request order [TARGET] after a genuine capacity shortfall. In the proposed queue the authority owns the pending request and rechecks eligibility and headroom before granting it. Record the reason, needed and available bytes, resolved floor, reservation and enrollment status, policy identifier and digest, request correlation and eventual release-to-grant decision. UI shows a waiting state and the actual numbers. Preserve the original request on recovery and give a typed refusal when evidence is unavailable. Queue wire fields and refusal telemetry schema are ABSENT — do not invent. `docs/AGENT_CONTRACT.md:109` · `docs/AGENT_CONTRACT.md:119` · `docs/b5/g02_private_runtime.py:169`
- Keep the private candidate policy and its custody checks as the baseline. Roll out any selected policy and queue with versioned semantics, a qualified installation, and consistent reporting on CLI, MCP and UI. Hold reservations for unsettled claims. Return bytes only after a correlated release and teardown proof. `LAWS.md:16` · `LAWS.md:17` · `docs/AGENT_CONTRACT.md:79` · `docs/AGENT_CONTRACT.md:114`

## Acceptance and rollback

| Gate | Positive evidence required [TARGET] | Negative control [TARGET] |
|---|---|---|
| DGX contention and release | Submit competing adds whose combined commitments exceed headroom. Record the first grant and the second waiting with `CAPACITY_BELOW_FLOOR` or `DESK_ADMISSION_HELD`, plus actual capacity numbers. Show the next grant follows verified first release and a fresh admission decision. Re-run private QEMU CLI and MCP G02 and verify the resolved DGX floor is 32 GiB [TARGET]. | Suppress release proof or corrupt accounting. The pending request must not start, and the original reservation remains held. |
| Fail-closed evidence and bounds | Use a qualified profile and a current host sample with enough headroom to demonstrate a grant under the recorded policy. | Remove, corrupt or duplicate capacity evidence, or remove the enrollment or incumbent proof. Verify refusal before grant. A lower override, mismatched pins and a request that breaches the cap must also fail the relevant gate. |
| F3 x64 / HP ProDesk | Use a pinned x86_64 image and closure, existing KVM access and an isolated display under a per-user install. Record the actual derived floor, reservation and qualification status. Run private G02 6/6 on CLI and MCP [TARGET] with correlated frame, saved effect, release and settled accounting. Join refusal and release telemetry to their run and policy. | Wrong-architecture pins, a tampered image or unproved KVM access refuse. An add beyond headroom waits without birth. An over-cap workload is contained and the host floor survives. |

`docs/b5/g02_private_runtime.py:169` · `docs/b5/g02_private_runtime.py:264` · `docs/b5/g02_private_runtime.py:2245` · `docs/b5/G02_LIVE_SCRIPT.md:169` · `docs/b5/G02_LIVE_SCRIPT.md:171`

F3 acceptance on the HP ProDesk is ABSENT — do not invent. Private x64 evidence, when obtained, qualifies its own surface. Installed G02 remains `STANDBY` and real authenticated-app T20 evidence is ABSENT — do not invent. If the policy, queue or enrollment fails qualification, suspend new grants under that generation, resolve pending requests explicitly and restore the last qualified policy for new admissions. Retain active reservations until verified settlement. A host that fails the restored predicate stays refused. `docs/b5/G02_LIVE_SCRIPT.md:171` · `docs/b5/g02_private_runtime.py:169` · `docs/AGENT_CONTRACT.md:109` · `docs/AGENT_CONTRACT.md:114`

## Ruling and resulting ADR

Ruling and resulting ADR are ABSENT — do not invent. The proposal stays open until affected owners record explicit review and a ruling. Single-front implementation choices remain with their owner. On approval, retain this discussion and link the new ADR with the ruling, affected fronts, effective revision and migration conditions.
