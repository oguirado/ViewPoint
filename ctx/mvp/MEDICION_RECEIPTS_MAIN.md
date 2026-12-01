# MAIN Firecracker receipts for Medicion

FC-BOOT-L Tier 1 and SCALER-B9 emit per-attempt Medicion receipts from the native MAIN owner. A regular qualification still requests its single attempt followed by its A/A reservation. The ABBA command requests one attempt per dispatch, with a fresh Tools reservation, a private owner journal and a durable assignment for each. A standalone qualification reserves its first attempt separately from its subsequent A/A pair.

## Files

| File | Contents |
| --- | --- |
| `$HOME/.local/state/viewpoint-main/fcbootl-r7-med/f2-next/r7` | R7 runner provisioned for the `-next` service |
| `$HOME/.local/state/viewpoint-main/fcbootl-b9-med/f2-next/b9` | B9 runner provisioned for the `-next` service |
| `<run>/plan.json` | Ordered assignments with build, boot, common pins, arm and ordinal |
| `<run>/<join_id>/assignment.json` | Durable MAIN assignment |
| `<run>/<join_id>/stages.jsonl` | Append-only MAIN ledger with every lifecycle edge |
| `<run>/<join_id>/c03-stages.jsonl` | Incremental Medicion observer input for `--stages-file` |
| `<run>/<join_id>/dispatch-deadline.json` | Dispatch deadline and recovery command, when reached |
| `<run>/<join_id>/observation.json` | Last durable PID, cgroup and resource checkpoint, when reached |
| `<run>/<join_id>/terminal.json` | One terminal with assignment, observations, outcome and recovery fields |
| `<installation>/runs/<run-id>/owner.json` | Private qualification configuration with the original job identities and current reservation descriptor |
| `<installation>/runs/<run-id>/journal/` | Private owner journal with `pending-tools.json` and `reservation-active.json` while reconciliation is required |
| `<runner-state>/journal/<authority_attempt_id>/outcome.json` | Grant-bound native outcome, including the authenticated guest result when available, saved before retirement |
| `<runner-state>/journal/<authority_attempt_id>/native-sandbox-status.jsonl` | Private startup and exit reports from the pinned sandbox supervisor, outside the guest workspace |
| `<runner-state>/journal/<authority_attempt_id>/native-stop.json` | Grant-bound roster, scope and workspace identities, socket lifecycle observations, and the status file identity recorded before graceful stop. Forced-stop intent and acknowledged pidfd signal delivery are checkpointed separately. |
| `<runner-state>/journal/<authority_attempt_id>/native-exits.json` | Grant-bound exit observations, cgroup and workspace identities, and socket lifecycle observations, saved before collecting the teardown inventory |
| `<runner-state>/journal/<authority_attempt_id>/native-retirement.json` | Observed Tier 1 process exits and the owned leaf and workspace identities, saved before removing either directory |
| `<runner-state>/journal/<authority_attempt_id>/retirement.json` | Grant-bound retirement proof and observation time, saved before publishing custody evidence |
| `<runner-state>/journal/<authority_attempt_id>/settlement.json` | Durable checkpoint joining the native outcome, authenticated guest result when available, and signed custody witness |
| `<runner-state>/journal/<authority_attempt_id>/terminal.json` | Native outcome, published before the Tools release request |
| `<runner-state>/journal/<authority_attempt_id>/release.json` | Verified Tools-signed release debit. A pending release can reuse this durable receipt. |

The per-run directory under the installation is `<runner-state>`. Regular runs place `<run>` under `<runner-state>/journal/medicion/<block_id>`. Paired runs use the path passed to `--output`. An interrupted run can be closed with `fcbootl-paired.py --recover --output "$run"`. The coordinator acquires the run lock before publishing `plan.json`. Recovery fills missing terminals for attempts whose owner lock is available and retains existing terminal bytes. It preserves an interrupted append in the full ledger and rebuilds the C03 export from complete rows. Recovery supplies a runnable coordinator command for older plans without saved recovery fields. For a paired runner, the dispatch deadline is 180 seconds [TARGET]. Offline runner description has its own 30-second deadline [TARGET]. A deadline holds subsequent assignments and releases the run lock. The owner's output is isolated from the coordinator's stdout and stderr, so callers reading pipes receive EOF at coordinator exit. The active owner retains its attempt lock and completes native settlement. Recovery reports `MEDICION_RUN_STILL_OWNED` with a retry command while that lock is held. For a pending Tools transaction, use the runner's `--run-id <run-id> --replay-pending` command. It opens the original owner state, verifies the signed witness, reinstates the native terminal from the checkpoint if needed, and reuses the journaled transaction ID if the signed debit still needs retrieval. It verifies and keeps the signed debit before clearing the pending transaction. Reconciliation also closes the original reservation when one remains active. A Medicion terminal records the original attempt outcome.

Before freezing the leaf for forced stop, the owner durably records the intent in `native-stop.json`. The record binds the grant, boot, fenced launch, leaf, roster and status file identities. Replay verifies the roster before resuming a pending signal against the recorded runtime pidfd or thawing the drained leaf. The owner checkpoints acknowledged signal delivery before thawing. A waiter outside the workload leaf reaps the supervisor and persists its actual wait result in `native-supervisor-wait.json`. Replay requires the bound wait result, the pinned supervisor's complete runtime status reports, an empty leaf and absence of the recorded process identities. Without a delivery checkpoint, runtime status `137` [CITED: Linux wait convention] is ambiguous. Replay records the runtime exit as `unobserved` in `native-exits.json` and retains the original claim as `OUTCOME_UNKNOWN`. For proved exits, replay verifies the workspace and socket inventory, removes the drained leaf and workspace, and uses the original native outcome and retirement proof to publish custody evidence. An older stop checkpoint without an independent supervisor wait result, or a mismatched or incomplete exit report, keeps the claim fenced. For a pre-upgrade retired attempt with a matching signed witness and a pending release but no guest result, replay records `OUTCOME_UNKNOWN` with reason `ORIGINAL_NATIVE_RESULT_UNAVAILABLE` and reconciles the original release transaction. After cleanup, replay returns the most recent verified debit in the original journal without a Tools request. The native terminal and debit files retain their original bytes.

## Field map

| Fields | Source |
| --- | --- |
| `boot_id`, `attempt_id`, `join_id`, `role`, `run_id`, `arm`, `ordinal` | Host boot UUID and durable MAIN assignment. The MAIN attempt and join IDs are allocated before Tools grants admission. |
| `build.head_sha`, `build.tree_sha`, `pins` | Checked-out MAIN commit and tree. The runner checks tracked runtime files against that commit. Common pins include the host, Tools socket and service incarnation, signer IDs, profile, RAM, lease TTL, PSI policy, guardian, sandbox and leaf caps. |
| `cgroup`, `cgroup_unit`, `processes[]` | Actual launcher and process cgroups from `/proc/<pid>/cgroup`. Each process row carries `pid`, kernel `starttime`, role, cgroup and its systemd unit including suffixes such as `vp-fcbootl.service`. |
| `authority_attempt_id`, `capsule_id`, `vm_incarnation` | Verified Tools grant attempt and slot IDs. The VM incarnation is the native invocation ID recorded after Firecracker acknowledges `InstanceStart`. |
| `memory_peak_bytes`, `cpu_usage_usec`, `resource_sample_final` | Workload leaf `memory.peak` and `cpu.stat:usage_usec`. A final sample is taken after draining the leaf and before removing it. The checkpoint may hold an earlier sample after an interruption. |
| `allowed_cpus`, `workload_effective_cpus`, `workload_cgroup` | Owner scope `cpuset.cpus`, set by systemd `AllowedCPUs`, and workload leaf `cpuset.cpus.effective` and path. |
| `ram_reservation_bytes`, `reservation_start_mono_ns`, `reservation_end_mono_ns`, `reserved_gib_seconds`, `release_receipt_id` | Signed grant and verified signed release. GiB-seconds equal granted bytes multiplied by the signed reservation interval, converted to GiB and seconds. The result is a decimal string. |
| `outcome`, `reason`, `retry_after`, `next_command` | `ok`, `refused`, `timeout`, `crash` or `held` with the reason and recovery action. `retry_after` is in seconds when an interval is known. A pending Tools transaction takes precedence over a lower-level timeout and supplies the original runner’s replay command. Evidence unavailable at the reached edge is JSON `null`, or an empty process list if no process identity was observed. |

The C03 wire reference is `vp-medicion-0/w23c/out/c03i/replay.sh` and the observer contract is `toro-0/ctx/obsattr/MEDICION_SCHEMA_STAGES.md`. Rows contain `stage`, integer `t_mono_ns` from `CLOCK_MONOTONIC`, `boot_id`, `join_id`, `role`, `attempt_id` and `run_id`. The successful sequence is `pre_attach → launcher_start → sdk_attach → create → ready → work_start → work_end → verify → stop → retire → debit-signed`. On paired runs, the coordinator stamps `pre_attach` before invoking the scoped runner. In regular qualifications the scoped owner stamps it on entry to each attempt. `sdk_attach` records the verified native Tools socket connection, `verify` follows the workload oracle, and `debit-signed` follows verification and publication of the signed release. A failed attempt records the edges it reached. Point the observer at `c03-stages.jsonl`. Its C03 parser rejects `verify` and `debit-signed` as a different stage family. The export preserves the accepted rows and their original timestamps. The full ledger retains verification and signed debit. The `ok` gate requires launcher, Tools, supervisor and VMM PID/starttime pairs, nonempty workload cgroup, effective CPUs and allowed CPUs, a final resource sample and the signed release ID. A measurement storage fault holds the receipt while the owner continues native retirement and verifies the signed release.

## Tools handoff

Read the historical R7 acceptance at `waves/ACC/FC-BOOT-L-LIVE-TIER1_ACCEPTANCE.json` in the MAIN campaign. It binds `waves/LIVE/run-fcbootl/TIER1/capsule_profile_headless_sumsq_v1.r2.json` to the qualified R7 workload. Current attempts carry the exact selected profile in `tools/profile.json`, including image, init, kernel, configuration and runtime digests.

| Path under the Medicion attempt | Captured evidence |
| --- | --- |
| `tools/stages.jsonl` | Client request before per-attempt SDK attach, C03 lifecycle edges with their original stamps, grant verification and claim, VMM execution, API readiness, sandbox mount verification and first independently verified work. The producer is the MAIN coordinator or owner. All recorded stamps use host `CLOCK_MONOTONIC` nanoseconds. |
| `tools/INDEX/SLOT.json` | Tools attempt, lease, slot, profile hash, admission request ID and the signed grant's receipt reference. |
| `tools/{admission,decision,teardown}/{units,pids,holder,cgroup,helpers}.json` | At admission, record launcher and Tools identities and the granted slot. At authenticated ready, sample the bound holder and workload leaf before dispatch. At teardown, capture cgroup counters and final membership evidence before removing the leaf. Phase inventories recheck PID and starttime and report the current cgroup and unit. The observation retains earlier sightings, and teardown holder `exit_members` retains the observed exits. |
| `tools/debit.json` | Verified Tools-signed release, joined to the MAIN attempt and timestamped before `debit-signed`. |
| `tools/guest-output-<input>.json` | Authenticated guest SUMSQ result and independent MAIN arithmetic oracle, tied to the attempt and VM incarnation. |
| `tools/transactions/<transaction_id>.json` | Observed socket operation and reply code for joining the Tools grant, claim, refusal or release to its transaction. Verified grant and release signatures remain in the native journal. |

The image is local and digest-pinned. No image pull occurs. A separate guest-init timestamp and the Tools decision-time `ledger_generation` are AUSENTE from the MAIN observations. Tools can join its own ledger using the attempt, slot, grant receipt and transaction IDs. A failure preserves observed rows and leaves later stages absent.

## Paired command

Use two installations for the same workload with distinct MAIN build identities. The supplied R7 and B9 profiles represent different pinned workloads. Each runner's `--describe` verifies its offline pins, connects to the provisioned Unix socket without sending a request, and checks the peer against the active systemd service's main PID. The description includes the peer's PID, starttime, cgroup unit and systemd invocation ID. The command refuses mismatched boots or pins and uses `ABBA` blocks with a final `AB` when needed to keep the counts equal.

```sh
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -- \
  taskset -c 0-15 env -u DISPLAY -u WAYLAND_DISPLAY \
  "$HOME/.local/state/viewpoint-tools/fcbootl/venv/bin/python" -I -B \
  daemon-adapter/tools/fcbootl-paired.py \
  --build-x "$BUILD_X_RUNNER" --build-y "$BUILD_Y_RUNNER" \
  --attempts-per-build "$N" --output "$NEW_RUN_DIR"
```

Each paired dispatch uses its join ID as the private qualification ID and opens, draws from and closes a current Tools reservation. A standalone qualification can use an explicit fresh identity or let the runner allocate one. The runner prints the original replay command in `MEDICION_OWNER_RUN`.

The paired coordinator refuses reused Tools attempt IDs, VM incarnations and release receipt IDs across successful dispatches. For R7 live acceptance, append `--accept-live "$R7_SITE_JSON"` to the paired command and use an even positive attempt count. The gate checks `vp.fc_service_identity/v1` on the verified Tools listener before and after dispatch. It requires the revision pinned by the selected R7 site, complete matching ABBA attempts, completed resource markers, the independent guest oracle and a fresh Tools-signed debit for each attempt. It writes `<run>/live-acceptance.json` only after the checks pass.

```sh
"$QUALIFICATION_RUNNER" --run-id "$FRESH_RUN_ID"
"$QUALIFICATION_RUNNER" --run-id "$FRESH_RUN_ID" --replay-pending
```

The runners enter user scopes with `MemoryHigh=6G`, `MemoryMax=8G` and CPUs `0-15` [TARGET]. Actual Firecracker dispatch carries `"resource":"fc"` on both LIVE_LINES markers. The offline checks issue no Tools transaction.

## Verification

Run the offline acceptance gate with the provisioned Python and the campaign contract and Medicion observer pins in `FC_BOOT_CONTRACT_ROOT` and `MEDICION_C03_OBSERVER`.

```sh
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -- \
  taskset -c 0-15 env -u DISPLAY -u WAYLAND_DISPLAY \
  "$HOME/.local/state/viewpoint-tools/fcbootl/venv/bin/python" -B \
  -m unittest discover -s daemon-adapter/internal/headless -p test_fc_boot_medicion.py -v
```

- Discovery runs `NativeMedicion.test_medicion_c03`. The offline C03 acceptance check runs the native owner and signed release validation with a disposable runtime and fixture authority. The unchanged Medicion `observer-v2/observer.py` parses the emitted C03 export and validates its terminal edge. The preceding writer revision returns `stage_identity_invalid` on the same check [MEASURED].
- The settlement kill controls run under `unshare -Urpf --mount-proc` in `daemon-adapter/internal/headless/fc_boot_settlement_kill_test.py`. They stop the original owner before and after the settlement checkpoint, at the native terminal, Tools signature, local signed debit and pending removal. They also reproduce the pre-upgrade release-before-terminal journal and call replay after cleanup. The forced-stop controls cut the owner before and after signal delivery. The supervisor-exit control verifies that a killed supervisor cannot borrow the runtime's exit code. The populated-leaf and torn-report refusals carry the original transaction ID plus `reason`, `retry_after` and `next_command` [MEASURED].
- The consecutive-run controls verify disjoint private journals and distinct current reservations. Each paired dispatch opens, draws from and closes its reservation [MEASURED].
- The custody contrast fails the first observation checkpoint after a signed grant. The fixed owner retires the runtime, persists the verified signed release and records a `held` measurement terminal bound to that release [MEASURED].

- B9 returned `B9_PREFLIGHT_OK` [MEASURED]. The offline receipt records `registration=verified_offline`, `settlement=offline`, `wrong_ram_receipt=refused` and `release_replay=settled`. Its historical R7 reference is `same_user:c1b3ef4189822b57b7adf796a4160175`, SHA-256 `a6ccf608f8b9471b68a71c3baf1ab155a0efa152333a01f8257c300e16ddb79f`. Receipt file `$HOME/.local/state/viewpoint-main/fcbootl-b9-med/preflight.json`.
- R7 returned `R7_REFUSED` [MEASURED]. Its Tools checkout expected `c127d38fccfff63130ddce0da6241391f7e1633d` and resolved to `dc8e520fbd2f87aeaa3780fa7bfdf0818674ee92`.
- The `f1-next` runner checks returned `R7_PREFLIGHT_OK` and `B9_PREFLIGHT_OK` [MEASURED] for the configured `vp-fcbootl-next.service` socket. Both checks validate the same single-draw descriptor the live runner constructs. B9 keeps the original R7 public witness pin for historical verification and uses the provisioned `-next` witness key for current settlement. Its new offline receipt is `$HOME/.local/state/viewpoint-main/fcbootl-b9-med/f1-next/preflight.json`.
- The pinned Tools code accepted both generated single-draw descriptors against the registered profiles over a disposable Unix socket [MEASURED]. It refused a changed host, signed a fixture debit bound to each grant and witness, closed each reservation, and left no fixture charge [MEASURED].
- The preflight and disposable-socket checks above provide offline evidence. A live run is verified by its own `live-acceptance.json`.
