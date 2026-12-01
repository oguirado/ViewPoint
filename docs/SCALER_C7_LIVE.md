# Scaler C7 live restore

The headless driver runs in a private MAIN user scope. It admits a parent and a child under the same credential-free, snapshot-enabled Tier 1 profile. Mark captures the parent's Firecracker state and RAM while the guest command stream is fenced. The child loads the point, reads the baseline, then changes its guest marker. Back fences and transfers the old child's reservation through Tools. A fresh authenticated read on the replacement and a separate read on the surviving parent must both match the baseline. The host retains the original act record. MAIN signs physical custody evidence and verifies the Tools-signed releases for the parent, old child and replacement.

## Provisioning

The installed launcher expects a private `owner.json` next to it. It takes these fields from the same Tools-next deployment and approved MAIN cell.

| Field | Value |
|---|---|
| `service_config`, `service_sha256`, `service_revision` | Canonical path to the private Tools-next service configuration, its JCS SHA-256 and the approved full revision returned by the activated service's `identity` operation. Tools must also publish a READY record for the current activation. |
| `admission` | Existing `vp.admission_request/v1` fields for this host and boot, with a registered `firecracker` profile. The driver supplies the request IDs. The profile must pin the operator-owned, network-free rewind broker and enable snapshots. |
| `tools_signer`, `main_signer` | The existing `iss`, `kid` and `key_path` descriptors. Use the Tools public key and the local MAIN witness key from that deployment. |
| `runtime.artifacts` | Canonical paths for `firecracker`, `kernel`, `broker` and `config`, plus the BusyBox `path` and `sha256`. The profile pins the Firecracker, kernel, broker, derived initramfs and config. |
| `runtime.sandbox`, `runtime.leaf_caps` | The approved bubblewrap `path` and `sha256`, and the finite R7 leaf cap fields for the registered custody root. |

## Readiness

`--check`, `--diagnose` and `--run` qualify the same protected provisioning, native artifacts, READY record and Unix peer. The READY note must come from `Tools`, carry integer `rc` `0` [TARGET] and name the socket, `unit=vp-fcbootl-next`, the READY pin and the current `invocation=<InvocationID>`. The `identity` request verifies the listener's UID and PID and reads its running revision, boot, host, authorization mode, cutover digest and Tools signer. The driver rechecks the invocation and socket after qualification. An unbound note yields `TOOLS_NEXT_READY_UNBOUND`. A conflicting identity yields `TOOLS_NEXT_IDENTITY_UNVERIFIED`. A restart during the check yields `TOOLS_NEXT_INVOCATION_CHANGED`.

The driver validates the full ledger, including rows after a matching READY and a complete final record at EOF. Oversized foreign rows use a streaming parser whose nesting stack can spill to disk. The competing-front check tracks unmatched Firecracker starts in a disposable SQLite file with a bounded cache. Malformed JSON, duplicate scope keys and oversized C7 evidence yield `LIVE_LINES_INVALID`. An open competing front yields `LIVE_FRONT_BUSY`. The writer repeats that check under the exclusive ledger lock before appending `START`.

## Tools binding for C7

The restore implementation is `19603ce2980ae37efb1e8a052f7219b8208ceb96` [CITED: Tools git]. The READY pin is `795f65f806a44441dcdd8b9c954eab4ddbb13c8a` [CITED: round-5 readiness evidence]. Service revision readback was introduced at `a5221d8949ad0565ab9cf7c211fc470890de27ca` [CITED: Tools git]. The offline Tools-next fixture pins `1a821c2bd168743859cfa44d6f25758748b7f865` [CITED: Tools git]. An installed revision readback needs its own qualified activation.

Tools accepts JSON frames with `op`, `body` and `transaction_id` on the same-user FC-BOOT-L socket. Use the original transaction ID and identical body after transport uncertainty. The restore request and state definitions reside in `tools/vp_tools_schemas/restore.schema.json` at SHA-256 `5fdfa27efea846fa65e5c99e8371128d6dbd69812d449ac065eb46261a4f87ea` [MEASURED]. The common binding is `{host_id,boot_id,slot_id,lease_id,epoch,attempt_id}`. Restore replies use `vp.restore_state/v1`. Embedded grants and releases carry the pinned Tools Ed25519 signer. MAIN signs reap witnesses and publishes independent `vp.fc_custody/v1` evidence.

| Dependency | Operation and request body | Reply and recovery |
|---|---|---|
| D1 | `identity {}`, `grant vp.admission_request/v1` | `vp.fc_service_identity/v1` on the authenticated socket. A signed `vp.admission_grant/v1` binds the request and `receipt_ref.{id,sha256}` to `admission_decision_receipt/v0.2`. |
| D1 | `claim {binding… ,boot_owner,create_request_sha256}`, `release vp.reap_witness/v1`, `tombstone {binding…}` | Claim echoes its exact binding and expiry. Release verifies MAIN's witness and Tools' independent custody before issuing `vp.slot_release_receipt/v1`. An expired unclaimed C7 grant uses `unclaimed_fenced` where eligible. |
| D2 | `restore-fence {restore_id,parent,old_child,checkpoint,old_claim_sha256}`, `restore-status {restore_id}` | `fenced` pins the parent and denies old-child claim replay. The checkpoint has a `vp.restore_checkpoint/v1` manifest and digest-pinned disk. Status returns the durable bindings, phase and original dispatch transaction when present. |
| D2 | `restore-cancel {restore_id,reap_witness}` | `canceled` with the original signed release after independent old-child retirement, while the phase is still `fenced`. |
| D3 | `restore-transfer {restore_id,request,reap_witness}` | `transferred` with the old child's signed full release, fresh replacement grant and new `channel_sha256` in a single Tools transaction. The parent stays charged. |
| D3 | `restore-authorize {restore_id,child,channel_sha256}`, `restore-settle {restore_id,evidence_ref}` | The first authorize reply carries `dispatch_authorized`. Replay and status are passive. Settle requires independent `vp.restore_effect/v1` evidence bound to the original dispatch and returns `completed`. |
| D4 | `restore-status {restore_id}` | Owner-scoped Firecracker lookup for a known restore. |
| D4 fixture | `session restore <session> --point <point>`, with optional `--no-rescue` | `session.restore` dispatches the registered MAIN fixture owner command. |
| D4 fixture | `session rewind-to-event <session> <event>`, with optional `--no-rescue` | `session.rewind_to_event` maps to `session.resolve_event` with effect class `prepare_only`. |
| D4 fixture | `session operation <request-id> --json` | `session.operation` reads the original scoped operation by its host-issued request ID. |

The signed `vp.event.registry/v1` fixture is `tools/vp_event_registry/registry.slu02.fixture.v6.json`, published at `7716c54d0b1fe9c01e98be83244d46997e7b5fc9` [CITED: Tools git]. Its pin in `tools/vp_event_registry/registry.slu02.fixture.v6.pin.json` identifies registry `slu02-fixture-v6` and digest `50a5490d3762ca4fabc170b4ea1b4b54f8017b3ab37fbb511c1827c33a9d5bce` [CITED: Tools git]. `tools/vp_session_wire.py` uses a host-delegated `VP_SESSION_FD`. Restore and event selection carry `--request-id`, `--expect-generation`, `--durability` and `--json`. Replies use `vp.session.command_result/v1` from `tools/vp_tools_schemas/vp_session_command_result.schema.json`. At `1a821c2bd168743859cfa44d6f25758748b7f865`, `tests.test_vp_session_events.SessionReleaseTests.test_committed_release_matches_installed_code` refuses the carried registry with `signed registry differs from installed fixture contract` [MEASURED].

Tools' signed live U02/U09 registry bindings and the qualified checkpoint-bound event selection and operation lookup receipt are AUSENTE — no inventar. Round one remains on HOLD until Tools publishes those bindings with live authority and MAIN can qualify the installed owner, artifacts and current activation.

The selected accounting path uses full independent old-child retirement and a fresh charge. A signed protocol for retaining the old child's backing is AUSENTE — no inventar. The native profile tuple describes guest memory in MiB, vCPUs, outer memory bytes, PID cap, swap bytes, disk bytes and isolation, in that order. `runtime_artifacts` verifies `(256, 1, 512 << 20, 64, 0, 0, "vm")` and the guardian, VMM, kernel, broker, derived image and config pins [CITED: `fc_restore_live_native.py`]. The approved effective configuration serialization, C7 profile digest and measured ring capacity require the live owner's registry evidence.

## Sealed point

Mark publishes guest state and RAM as one AES-256-GCM artifact. The header is additional data, so the recorded sizes are bound to the sealed bytes. The point secret exists only in the private owner journal, beside the parent grant, and never in the artifact. The guest reset token is derived from that secret, because a restored guest keeps the token of its first boot. A restore that cannot open the seal removes the unverified bytes before it fails: `unpack_point` deletes every section it decrypted when a later section or the manifest check fails, so this depends on no caller.

Native restore checks the grant after unsealing, after VMM startup and after loading the paused snapshot. A grant that expires during snapshot load leaves the guest paused for guarded retirement.

## Replay

`--run` repeats preflight and uses the same durable episode and transaction identities on retry. A new identity requires a missing or empty attempt journal under the owner lock. Surviving records with a missing identity yield `OWNER_JOURNAL_UNVERIFIED`. A completed episode is re-derived from MAIN's signed completion, the signed grants, reap witnesses and Tools release receipts, and the published readback. Verified replay can close an interrupted `START` with `completed`. Diagnosis also correlates completion with authenticated `restore-status` and reports damaged evidence as blocked. These verification reads preserve the journal.

## Custody after a failure

Before a transfer, every launch retires through an ordinary Tools release. Once the fence exists, Tools decides what it still holds.

| Tools phase when the driver fails | Driver action | Result |
|---|---|---|
| `fenced` | Cancel the restore with the signed old-child witness, then release the parent | Every reservation released |
| `transferred` or `dispatch_pending` | Reap live custody behind a signed witness and write `hold.json` | Reservation stays held with Tools |

An attempt whose VMM was never spawned closes as `never_started`. `NativeTier1` proves it from the empty leaf and the sockets that were never created, MAIN signs it like a reap, and Tools releases it before a transfer. After a transfer it stays held like any other custody, with that witness in its attempt journal.

While custody is live, the driver keeps answering Tools for up to five seconds when Tools answers `SERVER_BUSY` or not at all, each time replaying the same transaction. A failure that outlasts that budget settles custody like any other. Before a transfer this ends the episode: every launch is released and the state directory is `terminal`. Once the independent readback is on disk the episode is `resumable`: Tools keeps the dispatch transaction, so the next `--run` settles under that identity, releases every attempt and dispatches nothing again.

`hold.json` records the Tools phase, the dispatch transaction and the code of the latest failure, keeping the first one as `first_code`.

## Limits of this Tools pin

These are properties of Tools at `795f65f8`, not of the driver.

- Tools admits no cancel after a transfer. `restore-cancel` answers `LEASE_CONFLICT` outside `fenced`, `release` is blocked for the child while the restore is `dispatch_pending` and for its parent until the child is released, and `restore-settle` requires an effect with `effect_count` `1`. A held dispatch whose readback evidence is missing or refused stays with Tools until Tools reconciles it. The driver never leaves a VMM running unattended and never adopts one: the parent and the replacement are reaped behind signed witnesses and never released unproved. Whether the parent should outlive a held dispatch is an operator decision; today it does not.
- Tools replays a committed `restore-authorize` as passive state and never issues its permit again. When that reply is lost, MAIN never dispatches and holds.
- The sealed point is opened and proved before a VMM is spawned, so a tampered or unreadable seal never reaches a VMM and closes as an attempt that never started. Tools verifies the sealed bytes at transfer and at authorization, so this needs a change of the artifact between the two. After the transfer the reservation still stays with Tools.

## Refusals

Every refusal carries `reason`, `retry_after`, `next_command` and `required_changes`. A transient failure (`OUTCOME_UNKNOWN`, `SERVER_BUSY`) names `--run` while the journal is `ready`, `resumable` or `completed`. It supplies a positive `retry_after` in seconds, using the Tools delay when valid and the driver's retry budget otherwise. A transient `--check` refusal repeats itself with a valid delay. Other recoverable run refusals lead to `--diagnose`.

| `--diagnose` status | Meaning | `next_command` |
|---|---|---|
| `ready` | No attempt is claimed, Tools is ready and provisioning verifies | `--run` |
| `completed` | The stored completion record verifies again | `--run` |
| `resumable` | A transient failure interrupted a transferred restore after its independent readback was recorded | `--run` |
| `blocked` | Tools holds reservations, a preflight check refuses, or journal evidence fails verification | Scoped read |
| `terminal` | Signed, attempt-bound release receipts cover the recorded reservations and any recorded fence is reconciled | none |
| `interrupted` | An attempt or dispatch remains unresolved | Scoped read |

`--diagnose` uses the read-only Tools `identity` and, for a recorded restore fence or dispatch, `restore-status`. It reports the qualified current phase or the reason verification failed. Its scoped next action is `reconcile_readonly` with a verified `transaction_id` or `attempt_id`, or `diagnose_readonly` with `{"scope":"this_record"}`. The emitted command invokes the driver with the same protected paths. A scoped read ends after returning the result, including the owning front and its required evidence when recovery remains blocked. The read preserves all journal records and reservation state.

One state directory holds one episode. After `terminal`, another episode needs another state directory. Normal execution writes an `fc` START and END pair under the episode's invocation ID. A run that ends in a hold writes `END` with status `held`.

## Native evidence

Two gates run real Firecracker on KVM inside the pinned Bubblewrap sandbox. Both need an isolated PID namespace with disposable delegated cgroups: start a user scope with `MemoryHigh=6G` and `MemoryMax=8G`, `Delegate=yes`, an empty display and CPUs `0-15`; inside it create a `runner` child cgroup, move the shell into it, enable `+cpuset +cpu +memory +pids` on the scope and export its path as `FC_BOOT_Q2_CGROUP`; then run `unshare -Urpf --mount-proc unshare --map-user=1000 --map-group=1000 -- python -B -m unittest <target>` with `FC_BOOT_CONTRACT_ROOT` and `FC_BOOT_TEST_ASSETS` (the pinned `firecracker`, `vmlinux-6.1.188` and `init-aarch64`). The scope needs the default slice: `cpuset` is not enabled below `newton-ia.slice`.

| Gate | Target | What runs |
|---|---|---|
| Tier 1 custody | `test_fc_boot_tier1.NativeTier1Q2` | The base cell: spawn, sandbox, seccomp readback, drain and release |
| Sealed point | `test_fc_restore_live_native.NativeC7Q2` | `NativeC7` launch, Mark, sealing, unsealing, snapshot load and custody, with the R7 guest greeting in place of the rewind reset |

The sealed-point gate boots and marks a parent, then resumes VMs from the sealed artifact. Each proves the token of the parent's first boot. The tamper test flips a byte, checks that no VMM starts, then exercises the real owner and native custody handoff. It verifies the signed `never_started` witness, its published evidence and the attempt terminal. The parent stays live throughout this test. The `C7_NATIVE_TIMING` line measures the substitute R7 guest.

Run `integration_fc_restore_g11.ApprovedRewind` in the same isolated Q2 scope with `FC_BOOT_C7_OWNER_CONFIG` pointing to the protected `owner.json` and `FC_BOOT_C7_TOOLS_SOCKET` matching the registered service configuration. This gate reads the registered profile and verifies the pinned artifacts without connecting to Tools. It alternates matched cold and sealed-fork starts, times the real authenticated rewind handshake, checks guest readback and retires each trial before starting another. The marked parent stays live throughout the trials. `C7_G11_TIMING` records the profile digest and raw readiness timings. The test fails if the fork throughput is below `2×` [TARGET] cold throughput, or if provisioning, readback or custody cannot be proved.
