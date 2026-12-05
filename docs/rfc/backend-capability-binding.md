# How should a slot bind its backend and advertised capabilities?

## Can a slot advertise Firecracker, browser, sandbox or live resize?

Answers: At the candidate, the public desk binding admits `vm` in `agent` mode with `notepad-vm` on `qemu-desk`. This draft proposes binding the backend and provider at admission and advertising only operations with an effective binding and evidence for the claimed surface. `docs/AGENT_CONTRACT.md:63` · `components/vp-direct/control/adapters_core/__init__.py:727`

**Status** · `DRAFT`

**Proposed sponsoring steward** · MAIN, with `vp-direct` responsible for the binding and contract proposal.

**Affected fronts** · MAIN, `vp-direct`, `OpenSuperficies`, UI and affected provider fronts. The Computer Use acceptance case also needs review by `vision-engine` and `wender-agent`.

## Current behavior at the candidate

The documentation candidate is `5a1e9b271265ff207ee3601c6547a4ec20a6af3e`. The public desk `add` dispatcher rejects a `program` argument or a tuple outside `("vm", "agent", "notepad-vm")` with `policy_denied`. The wider selector and kind declarations describe request shapes. The effective binding determines whether they can run. `guest status` is `PLANNED (ATA-C)`. The contract lists browser and sandbox as `PLANNED (ATA-D)`. The Wasmer sandbox is an ATA-D/F4 proposal. Its public binding is ABSENT — do not invent. `docs/AGENT_CONTRACT.md:63` · `docs/AGENT_CONTRACT.md:71` · `docs/AGENT_CONTRACT.md:72` · `docs/AGENT_CONTRACT.md:80` · `components/vp-direct/control/adapters_core/__init__.py:35` · `components/vp-direct/control/adapters_core/__init__.py:727`

| Evidence | Effective revision and surface | Applicability at the candidate |
|---|---|---|
| Private QEMU G02 | The prior review revision `d2b8190a28f74bf3b228b9d75b7ffdbde9b313da` has private CLI and MCP G02 6/6 [CITED] with an emulated UI sender. | Preserve the private result as the regression baseline. Installed G02 is `STANDBY`. Authenticated-app T20 evidence is ABSENT — do not invent. |
| Firecracker headless boot | The repository carries a separate private R7 custody and release receipt. | Retain headless qualification for its evidenced workload. A graphical host binding requires its own receipt. |
| F2-3A `PASS_WITH_FIXES` [CITED] | `f421e904b74acb5e83771be75598d95696e9c46a`, graphical Firecracker guest. The rendered editor and VPD1 vsock frame/input bridge produced a pixel-verified edit and verified teardown. | The candidate still has the QEMU-only public desk binding. Firecracker host-provider routing, custody and installed graphical qualification remain open. The guest receipt leaves a failed-save focus/generation issue open. |

`docs/b5/G02_LIVE_SCRIPT.md:171` · `docs/FC_BOOT_R7_PRIVATE_RECEIPT.json:182` · `components/vp-direct/control/adapters_core/__init__.py:727`

## Alternatives

| Alternative | Consequence |
|---|---|
| Keep the explicit QEMU binding and qualify new backends behind separate entry points. | Preserves the current surface. Each new entry point needs to establish the common admission, custody and result semantics independently. |
| Adopt the OS-1 profile-bound backend and provider [TARGET]. | Retains a shared slot lifecycle and keeps the selected backend stable across admission, execution and recovery. Each advertised operation needs a qualified binding. |
| Let clients select a backend directly or derive it from a new kind value. | Requires a new caller-visible contract and a policy for conflicting profile or backend inputs. Mixed versions would need an explicit migration. |

`docs/AGENT_CONTRACT.md:63` · `components/vp-direct/control/adapters_core/__init__.py:720`

## Proposed binding and compatibility

- Resolve the profile to a qualified backend, provider and surface before a grant. Core owns admission. The adapter reports prerequisites, candidate capabilities and pinned asset evidence. Publish only the capabilities supported by the versioned contract, the effective binding and current qualification. Store the resolved binding with the request and verify its backend, provider, incarnation and relevant asset pins across grant, launch, observation and release. A changed request under a claimed request ID or mismatched evidence must refuse before any duplicate birth. `docs/AGENT_CONTRACT.md:59` · `docs/AGENT_CONTRACT.md:119` · `components/vp-direct/control/adapters_core/__init__.py:740`
- Retain the current `qemu-desk` tuple and CLI/MCP envelopes. Move QEMU-specific inventory behind the QEMU adapter as part of OS-1. Keep admission, verified frames and authenticated-app takeover common to desk backends. Agent input pauses on `CONTROL_REVOKED` and resumes after confirmed app release and a fresh verified frame. Reconcile and release using the original binding. `docs/AGENT_CONTRACT.md:63` · `docs/AGENT_CONTRACT.md:73` · `docs/AGENT_CONTRACT.md:77` · `docs/AGENT_CONTRACT.md:78` · `docs/AGENT_CONTRACT.md:120`
- Publish schema changes with valid and invalid examples before producers and consumers use them. Roll out the shared operation registry, CLI and MCP registration manifests, router files and embedded pins as a coordinated generation. Keep previously pinned versions available through migration and settlement. Keep controls unavailable until the effective backend qualifies the capability. New public profile IDs, wire fields and backend-specific refusal codes remain ABSENT — do not invent. `LAWS.md:16` · `LAWS.md:17` · `LAWS.md:18` · `docs/AGENT_CONTRACT.md:63` · `docs/AGENT_CONTRACT.md:71` · `docs/AGENT_CONTRACT.md:72`

## Acceptance and rollback

| Claim | Positive evidence required [TARGET] | Negative control [TARGET] |
|---|---|---|
| OS-1 and QEMU compatibility | Private QEMU CLI and MCP each pass G02 6/6 [TARGET] with the Docker socket inaccessible. Confirm settled authority, exported evidence and zero retained reservations [TARGET]. | A mismatched backend, provider or incarnation fails verification. An unregistered backend refuses before grant. Conflicting arguments for a claimed request ID cannot start another desk. |
| F2 installed graphical Firecracker | After installed F1 acceptance, independently qualify the claimed host, public binding and authenticated-app surface. Show an incarnation-bound frame, an admitted input with visible readback, takeover and release, and signed teardown. Qualify Computer Use through `vision-engine` and `wender-agent` on the claimed CLI/MCP routes before advertising it. | A private headless boot receipt or F2-3A guest receipt alone cannot qualify host routing, public input or installed takeover. A stale frame must refuse. |
| ATA-D browser | Qualify the declared profile and isolated display independently. Verify the observed page URL and a visible effect, then verify release. | Refuse an observation from the operator's display and refuse input when a redirect violates URL policy. |
| ATA-D/F4 sandbox | Qualify the declared isolation profile and actual backend independently. For a Wasmer headless workload, prove the pinned input, expected result and teardown before offering the capability. | Refuse a wrong asset pin. Frame and input requests on a headless surface must refuse. |
| OS-3 live resize | `PLANNED`, QEMU first, with ATA-C resource readout. Grow against the host floor and record the new charge. Shrink only returns capacity after proof. Require the same incarnation and a fresh verified frame. Review any future microVM resize as its own claim. | A grow beyond capacity leaves the charge unchanged. A backend without proven resize refuses. UI sizing applies on next start until live resize qualifies. |

`docs/b5/G02_LIVE_SCRIPT.md:169` · `docs/b5/G02_LIVE_SCRIPT.md:171` · `docs/AGENT_CONTRACT.md:71` · `docs/AGENT_CONTRACT.md:72` · `docs/AGENT_CONTRACT.md:79` · `docs/AGENT_CONTRACT.md:80`

For each advertised claim, record revision, backend, provider, surface, transport, contract generation and independently reviewed receipt. If a positive or negative gate fails, withdraw the new advertisement and restore new admissions to the last qualified generation. Keep existing sessions on their recorded bindings and retain their charges until settlement is verified. Re-run the QEMU baseline before reopening rollout. `LAWS.md:17` · `docs/AGENT_CONTRACT.md:79` · `docs/AGENT_CONTRACT.md:120`

## Ruling and resulting ADR

Ruling and resulting ADR are ABSENT — do not invent. The proposal stays open until affected owners record explicit review and a ruling. Single-front implementation choices remain with their owner. On approval, retain this discussion and link the new ADR with the ruling, affected fronts, effective revision and migration conditions.
