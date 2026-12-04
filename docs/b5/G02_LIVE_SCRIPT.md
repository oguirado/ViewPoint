# G02 / T20 live script: the AI inside the Atalaya desk

Status: prepared, not executed. This is the sequence R3 runs after `R3_INSTALL_PLAN.md` step 8 prints `ready`. T20 is the installed deployment acceptance; it stays separate from the fixture receipts (`b5_desk_gate_integration.py:478`). Every path below is relative to the installed successor unless it is written in full. Facts the tree does not carry are ABSENT — do not invent.

## 1. Public desk operations

| Operation | CLI | MCP |
|---|---|---|
| Open and retire the desk | `mvctl capsule` with `add` or `stop` | `vp_capsule_call` |
| Focus the editor and send text or a key chord | `mvctl guest` with `focus` or `input` | `vp_guest_call` |
| Capture the guest framebuffer and saved document | `mvctl capture` with `guest_frame` | `vp_capture_call` |

Guest calls take the `capsule_id` and `incarnation` returned by `add`. Capture returns a
verified RGB24 frame and includes `document` when the guest has saved `note.txt`.

Takeover is not a CLI or MCP operation. Under same-user custody the operator and the
agent share one host UID, so no agent-carried request can prove a human caller. The
operator takes control by pressing **Take control** in the ViewPoint app. Core admits
`metaviewer.role_switch/v0.3` only from the UI attachment, and the daemon converts the
VM desk only on that relay. The agent CLI and MCP keep returning `policy_denied` for
`vp_capsule_call.role_switch`, including requests that declare an operator caller.
While the operator holds control, `vp_guest_call.focus` and `vp_guest_call.input`
return a `CONTROL_REVOKED` r34 refusal carrying `reason`, `retry_after`, `retry_on` and
`next_command`. Pressing **Release control** restores agent input behind a fresh frame.

## 2. Preconditions

| # | Must hold | How to read it |
|---|---|---|
| P1 | `b5_r3_install_preflight.py` printed `ready` and exited 0 | `R3_INSTALL_PLAN.md` step 8 |
| P2 | The qualified Tools provider published `desk:true` READY for the profile at the socket pinned by the owner record | `b5_desk_preflight.py --check` exits 0 |
| P3 | The owning front's `LIVE_LINES.jsonl` has no open `START` for `vm-desk:notepad-vm` | `b5_desk_gate.py --check` |
| P4 | The Core config, Core socket, session id, agent instance and Core instance of the running Atalaya desk, and the owning front's `LIVE_LINES.jsonl` | Read them from the authenticated attachment for the qualified installed generation. The final installed attachment receipt is ABSENT — do not invent. |
| P5 | `DISPLAY` and `WAYLAND_DISPLAY` unset in the agent shell; the operator has the graphical desk in front of them | `env | grep -c '^WAYLAND_DISPLAY=\|^DISPLAY='` prints 0 |
| P6 | Host memory above the floor and `/dev/shm` under 60 percent | `df --output=pcent /dev/shm` |

```sh
export G02_ROOT=<installed controller source root>        # R3_ROOT in the install plan
export G02_STATE="$HOME/.local/state/viewpoint-main/livedrv-B5"
export G02_PYDEPS="$R3_PYDEPS"
export G02_TAG="g02-$(date -u +%Y%m%dT%H%M%SZ)-$(head -c 4 /dev/urandom | od -An -tx1 | tr -d ' \n')"
export G02_STRING="ATALAYA-$G02_TAG"
: "${XDG_RUNTIME_DIR:?Set the user runtime directory}"
export MV_DESK_OWNER_CONFIG="$G02_STATE/owner.json"
export MV_DESK_INSIDE_OWNER=1
export MV_CORE_CONFIG=<Core config of the running desk>   # P4
export MV_CORE_SOCKET=<Core socket of the running desk>  # P4
export MV_SESSION=<session id>  MV_AGENT=<agent instance>  MV_CORE_INSTANCE=<core instance>   # P4
export G02_LIVE_LINES=<the owning front's LIVE_LINES.jsonl>   # P4
export PYTHONPATH="$G02_ROOT/daemon-adapter/internal/headless:$G02_ROOT/daemon-adapter/tools:$G02_ROOT/agents:$G02_ROOT/hackathon/mcp:$G02_ROOT/components/vp-direct:$G02_PYDEPS"
unset DISPLAY WAYLAND_DISPLAY
```

Two helper functions wrap the public entries. Both exit 0 only on `ok: true`.

```sh
g02_cli() {   # $1 = request id, $2 = JSON args, $3 = dry run (false|true)
    printf '{"schema":"vp.control.req/v1","request_id":"%s","op":"vp_capsule_call","context":{"caller":"agent","agent_instance":"%s","session_id":"%s"},"args":%s,"dry_run":%s}\n' \
        "$1" "$MV_AGENT" "$MV_SESSION" "$2" "${3:-false}" > "$G02_STATE/g02-$1.json"
    python3 -B -m metaviewer_agents.mvctl capsule --config "$MV_CORE_CONFIG" \
        --socket "$MV_CORE_SOCKET" --session-id "$MV_SESSION" \
        --agent-instance "$MV_AGENT" --core-instance "$MV_CORE_INSTANCE" \
        --timeout-ms 20000 --max-line-bytes 65536 --max-reply-bytes 65536 --json-arg "$G02_STATE/g02-$1.json"
}
g02_mcp() {   # $1 = request id, $2 = JSON args ; prints the JSON-RPC result
    python3 -B -c 'import json, os, sys
print(json.dumps({"jsonrpc": "2.0", "id": sys.argv[1], "method": "tools/call", "params": {"name": "vp_capsule_call", "arguments": {**json.loads(sys.argv[2]), "session_id": os.environ["MV_SESSION"], "request_id": sys.argv[1], "dry_run": False}}}))' "$1" "$2" \
      | VP_MCP_SESSION="$G02_STATE/mcp-session.json" python3 -B "$G02_ROOT/hackathon/mcp/vp_mcp/vp_mcp.py"
}
```

`mcp-session.json` names the installed tree as `repo` and the attach environment file as `attach_env`. Before the first call, `tools/list` through the same server must list `vp_capsule_call`, `vp_guest_call` and `vp_capture_call`. Discovery and direct calls require `MV_DESK_OWNER_CONFIG` to name an existing absolute file and the published MCP manifest and router registry pins to agree. If the desk tools are absent, check the attachment and re-run the install preflight. Refresh the router receipt, the CLI and MCP manifests, driver citations and the corresponding embedded pins together for a successor generation.

## 3. The sequence

| Step | Actor | Public operation | Expected receipt | Refusal that proves the fence |
|---|---|---|---|---|
| 1 Open | AI, CLI; then AI, MCP with a new request id | `add`, args `{"op":"add","kind":"vm","mode":"agent","profile_id":"notepad-vm"}` | `ok: true`; journal `desk-<run_id>/grant.json`, signed `vp.desk_launch_intent_receipt/v1`, `launch.json` inventory, `terminal-open.json` with `launch.id`; Tools-signed `vp.desk_launch_receipt/v1`; evidence `<launch id>.json` under `evidence_root`; `LIVE_LINES` `START` for `vm-desk:notepad-vm` with the `run_id` | a replay with the same request id and changed args gives `REQUEST_ID_CONFLICT` |
| 2 Focus the guest editor | AI | `vp_guest_call.focus`, select the filename, type `note.txt`, Tab through Open, Save and New into Document, then type the temporary `FOCUS` probe and call `vp_capture_call.guest_frame` | the bound focus acknowledgement and a verified frame showing `note.txt` in the filename and `FOCUS` in the document body | a mismatched incarnation or a probe outside the document body blocks marker entry |
| 3 Type the run-specific string | AI | select the temporary probe in Document, replace it with the run marker, then send the save chord in a fresh request | the fence record shows `authorized` then `delivered` for exactly one input unit; the run marker appears once in the saved note | the same text sent without a lease is refused, and no prefix reaches the guest |
| 4 Take control | operator, in the ViewPoint app | no public operation; the app sends `metaviewer.role_switch/v0.3` `role: "human"` from the UI attachment | the app shows the human control state for the desk tile; Core journals `BeginRoleSwitch` with `fenced: true`; the daemon returns `state_changed` with `control: "human"` and the app shows its correlated success | an agent CLI or MCP `role_switch` request is refused `policy_denied` with the same `run_id` |
| 5 Capture under operator control | AI | `vp_capture_call.guest_frame` with the open capsule and incarnation | document export and framebuffer capture, each with a digest and the `vp.active_desk_incarnation/v1` it belongs to; `G02_STRING` appears once in both | a capture addressed to a stale incarnation is refused |
| 6 Refuse further agent input | AI | `vp_guest_call.input` with a distinct marker | an r34 refusal with `code: CONTROL_REVOKED`, `reason`, `retry_after`, `retry_on`, and `next_command` on CLI and on MCP, with the same `run_id`; neither the new marker nor a prefix of it in the guest document or framebuffer | this step is itself the refusal proof; an accepted input fails G02 |
| 7 Release control | operator, in the ViewPoint app; then AI | after the verified `role: "agent"` transition, request one fresh `vp_capture_call.guest_frame` for the open capsule and incarnation. Verify and retain the frame and export before focus or input, including select-all. Then replace the note, save and capture again | a correlated release and pre-input `vp.active_desk_incarnation/v1` capture, followed by authorized and delivered select-all, text and save proposals and one restored marker in both the editor and export | an old incarnation, a frame from another desk directory or another digest name, an unverified frame, a missing or unordered delivery, or a changed saved frame fails |
| 8 Guardian recovery | AI, CLI and MCP | `add` against an owner record whose `guardian.path` is a broken JCS document; then the emitted `next_command` | `DESK_GUARDIAN_POLICY_MISMATCH` r34 refusal on both entries; each `next_command.argv` run inside its scope returns `opened` for the original `run_id`; the same argv with `--open` replaced by `--stop` returns `stopped`; no Tools reservation remains for the run | a refusal without `next_command`, or one that does not settle the original `run_id`, fails |
| 9 Release with reap witness | AI, CLI and MCP | `stop`, args from the `capsule_id` the step 1 reply returned | `stop-request.json`, `terminal-stop.json`, `closure.json`, `close-<attempt_id>.json` (`vp.fc_custody/v2`), `witness.json` (`vp.reap_witness/v1`) and Tools-signed `release.json` (`vp.slot_release_receipt/v1`). Require `disposition: released`, `release_basis: reaped`, `ram_released_bytes == grant.json.ram_reservation_bytes` and `LIVE_LINES` `END` with rc 0 | stop combined with `--desk-transaction` or `--replaces-run` refuses on the grammar before any signal |
| 10 Join the chain | AI | `b5_desk_gate.py --check`, then `b5_desk_driver.py --replay --desk-transaction <id>` | the owner-pinned Tools signer verifies `release.json`. Its `proof_ref` binds the witness id and canonical digest, and the witness `evidence_ref` binds the QEMU custody file and its raw digest. Replay returns the same signed release and leaves the unique `START` and `END` unchanged | an unsettled transaction keeps its open `START` and its charge |

Run the CLI and MCP lanes in separate cycles. Set `G02_INSTALL_PINS` to the qualified install pins file. Put Tesseract on the runner's PATH or set `G02_OCR` to its executable. At each prompt, click the named control on the printed surface in the ViewPoint app attached to that desk's Core session. Confirm once the tile shows the new control owner. `G02_RUN.sh` records the correlated `BeginRoleSwitch` and `FinishRoleSwitch` record numbers, the UI request ID, the desk session and surface, and the same-run public results.

The runner checks the filename and document body in separate frame regions. The first save needs a frame distinct from the focus probe. After refused input, verify the filename and body and require an unchanged export digest. On release the runner binds the post-release capture to the desk's own capture directory: the `shm` path, device and inode of `desk-custody.json`, at mode `0700` under the same user. It requires the reply to answer the request id it issued after the recorded `FinishRoleSwitch`, and it re-reads the active incarnation record around the call so a rebind cannot slip under the observation. The provider names each frame by the SHA-256 of its bytes and reuses the published file when an observation is unchanged, so the runner records `frame_publication` as `published` or `content_addressed` rather than reading a publication time out of the file: an unchanged picture stays a valid observation, and a file from another desk directory, under a name that carries another digest, or bound to another incarnation is refused. A caret repaint can change pixels while both text regions and the export remain unchanged.

The receiver appends `guest-input-gate.json` and `guest-input-evidence.json` after the delivery returns, so the runner polls both to a 20 s deadline and reads an absent or still-short append as settling. A contradictory record — another incarnation, an unordered handoff, or one proposal delivered twice — refuses at once.

The runner keeps the before-input and after-save RGB24 files, exported note bytes and JSON digests in the private `<runner-tag>-restoration` directory under `G02_STATE`. The before-input record includes the UI transition, active incarnation record and capture request. The after-save frame must differ from the before-input frame. Keep `guest-input-evidence.json` and `guest-input-gate.json` from the same directory to join each restored proposal to its receiver handoff. The capture provider can evict its original files from `/dev/shm` during the cycle. Use the retained copies to rehash the evidence. `fcbootl --replay-desk` is the separate owner entry for replay.

```sh
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G \
    bash "$G02_ROOT/docs/b5/G02_RUN.sh" cli
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G \
    bash "$G02_ROOT/docs/b5/G02_RUN.sh" mcp
```

Qualify the installed candidate at its durable final root through `b5_r3_install_preflight.py`. Prove a cold installation and exercise a startable prior generation before switching the installed default. Capture goes through the authenticated guest surface and export path. The QEMU product command uses `-display none -monitor none`.

### Private guest-agent qualification

The private CLI and MCP live cycles wait for ATA-B birth-fenced custody to clear `G02_CUSTODY_VISIBILITY_UNPROVED`. Current live receipts for the corrected runner are ABSENT — do not invent.

From the qualified checkout, run both private lanes without supplying attachment settings.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -- \
    bash docs/b5/G02_RUN.sh --private cli mcp
```

The bootstrap discovers the adjacent `b5-private-stack` package and requires its qualified profile, setup, guardian and credential provenance records. It verifies the durable guest-agent closure and pinned Tools archive, starts a private transient Tools authority and a headless Core session per lane, and publishes the owner, attach environment and MCP session records beside each lane's `LIVE_LINES.jsonl` and `cycle.log`. It resolves `G02_OCR` from the environment, or else the qualified OCR binary on `PATH`, and refuses before starting a unit when neither exists. Invalid lanes, including `--help` and unknown options, return the bounded refusal document with exit status 1. The runner attempts same-run settlement with the original Tools authority available. A confirmed Tools refusal before any reservation (capacity, `PSI_PRESSURE_EXCEEDED`, telemetry or admission) closes its `START` with a refused `END` while the authority still serves. When the stop answers with the same run's replay, the lane follows that emitted replay, bounded to three same-run driver commands. If a ledger remains open or Tools still reports a reservation, the next lane is blocked. The bootstrap retains the original run evidence and reports its custody status after the unit exits. The status command reads the private receipt without attempting a new admission. When the receipt records settled custody it reports `settled: true` with the authority unit, invocation, reservation count and whether the evidence export completed; a receipt that stopped at preflight reports `custody: none` with no runtime, and a receipt whose owned runtime survived its cleanup records that path and reports `custody: retained` at exit status 1, with a `--recover` `next_command` for the same receipt. Otherwise it returns the bounded `G02_AUTHORITY_UNSETTLED` refusal with `reason`, `retry_after`, `retry_on` and a `--status` `next_command` bound to the same receipt at exit status 1. The lane rechecks the enrolled profile, guardian and active Tools `READY` before the first add. The private lane sends the existing UI role-switch message over the verified UI attachment, then checks the corresponding Core journal records. Its receipts identify the sender as `emulated`. Installed T20 continues to require the operator's ViewPoint gesture.

Run `bash docs/b5/G02_RUN.sh --private --recover <receipts>` when a served authority stopped with an unsettled run and retained its runtime. The recovery verifies the receipt before it starts anything: the start, serving and unsettled outcome records name one unit and invocation, the retained runtime holds that authority's ledger and configuration at mode `0700`, the admission claim names this receipt, and each open run's attempt binds its lane ledger by device and inode and the original invocation. Inconsistent or missing evidence refuses with `G02_RECOVERY_EVIDENCE_INCONSISTENT` and a `--status` `next_command`. It then restarts the same unit name on the retained ledger, owner, journal and grant, re-extracts the pinned Tools archive, publishes its own `READY`, and runs the original run's emitted `--stop` and `--replay` in a private lane unit. It never opens a new run or sends a new admission. A replayed grant whose stored Tools outcome is a pre-reservation refusal closes as refused. The original records stay unchanged; the recovery adds `recovery-start.json`, `recovery-serving.json`, `recovery-outcome.json`, `recovery-desks-empty.json` and `recovery-settled.json`, and `--status` reports `recovered: true` with both invocations. The launcher cleans the runtime and releases the admission claim only after that settlement is proved. A second recovery of a settled receipt starts nothing. With pinned Tools `8a00cea`, a custodian that fails after VM birth remains unsettleable.

The bootstrap verifies the private Core and adapter against `daemon-adapter/internal/headless/b5_qualification.py`. The attached Core and the desk Core use the same qualified build. The Tools authority runs as a delegated user service with the host PID namespace and full host procfs. The Core lane has private temporary storage and shared memory. The existing desk custodian applies its isolation at birth. Before binding the Tools listener, the pinned verifier must see the bootstrap's probe inode while held and clear it after the descriptor closes. The bootstrap records `host_pid_namespace`, `verifier`, `device`, `inode`, `held_observation`, `released_observation`, `inode_matched` and `clear_after_release` in `custody-visibility.json`. The observation covers the whole delegated unit: the frozen desk subtree, the neighbouring `runner` leaf the custodian itself runs in, and the custodian. It refuses with `G02_CUSTODY_VISIBILITY_UNPROVED` when the held probe is not matched by device and inode, when it is not clear after the descriptor closes, or when any process inside that domain cannot be read completely. A holder can outlive or escape the desk scope, so a stopped desk still needs the independent release check.

The runner records the intended unit before startup. The transient authority and runner lock the same receipt while establishing whether the listener could admit a desk. A startup refusal seals the receipt against later starts. The launcher waits for systemd to show quiescence before removing the runtime and recording `runtime-cleaned.json`. After serving, cleanup also requires a bound outcome with zero runs and reservations, a matching `admission-desks-empty.json` with `populated: 0`, and completed evidence export. If serving began and settlement or export remains unproved, the runner preserves the original runtime, evidence and claim. It returns `G02_AUTHORITY_UNSETTLED` with the original code in `cause_code` when available.

The transient units send structured failure diagnostics to the user journal on stderr. The launcher also writes its refusal to the journal under `g02-private`. Read `launcher-failure-<stage>.json` and `authority-failure-<stage>.json` in the attempt receipt and `core-failure-<stage>.json` in each lane directory. These files identify the failing step, refusal code, reason, and available error or exit status. Runner failures include the step and run when the lane emitted a bound refusal. The files are owner-private and survive runtime cleanup. Use the journal for a service exit that prevents the unit from writing its own receipt.

The private provider verifies the absence of running `vp-fcbootl.service` and `vp-fcbootl-next.service` and checks their corresponding socket units while holding the admission lock. It records `state: absent` with the per-unit states and available bytes in `incumbent-reconciliation.json`. A quiescent unit reports `loaded/inactive` or `not-found/inactive`, substate `dead`, an empty control group, and no pending job. A service also reports MainPID zero. A historical InvocationID on a stopped service is compatible with quiescence. Live or unreadable state or a candidate endpoint that aliases an incumbent socket records `state: unproved` and refuses with `G02_ADMISSION_ACCOUNTING_UNPROVED`. The durable claim under `.g02-admission` names its unit, invocation and receipt and excludes other private authorities. The claimed authority uses its own `authority/ram-admission` directory for both `MV_RAM_ADMISSION_DIR` and the sealed Tools cutover. After collection, an authority that stopped before serving needs a recorded preflight refusal and bound runtime cleanup. An authority that served needs the bound settled outcome, empty desk cgroup record and verified runtime cleanup. A successor records the predecessor in `admission-takeover.json` before replacing the claim atomically.

The bootstrap verifies the seed profile JCS `942363a2ecc10ae2a5b97c5fca7fd430df97e166cbcf2b0dc559fc8e735f8145` and its remeasured baseline JCS `5802db7e7e5ea7000a045d20b6243bd69233a20a020683d806e016590fe6130f` [MEASURED]. It checks the private `notepad-vm` profile against `notepad-vm-memory.json`, which binds the booted profile, guardian, launch config, image and runtime to the peak and qualification log. The reservation takes the larger of the measured desk cgroup peak and configured guest RAM, adds the recorded margin, and rounds up to a whole MiB. The profile request, guardian cap, and Tools `outer_scope_cap_bytes` use this value. The guardian derives a lower reclaim watermark from the seed guardian's ratio; on the enrolled profile that watermark is 5637144576 bytes against 6442450944 bytes of configured guest RAM, so the throttle sits below the guest's own allowance. `memory-reservation.json` records `watermark_bytes`, `guest_bytes`, `watermark_covers_guest`, the derivation and the admission threshold, and the gap is reported open rather than re-derived, because a different guardian re-enrolls the qualified profile. The host floor is 32 GiB [CITED]. [Private host build](IMAGE_LAYER_OPERATOR.md#refresh-the-private-host-core)

A runner refusal puts `code`, `reason`, `retry_after`, `retry_on`, `run` and `next_command` at the top level and keeps the public entry's record under `refusal` with its `step`. After an open it carries a same-run stop command while retirement remains unproved. Once cleanup joins the signed release, the refusal offers a fresh cycle. The guardian control binds its refusals to its own run.

The guardian control requires the emitted recovery command to name the original run and its pinned `LIVE_LINES.jsonl`. Its cleanup uses the same ledger. A refused recovery keeps its original refusal code and verifies the closing `END` from the same-run stop. For a native readiness refusal, the custodian captures the guest diagnostic before retirement and keeps it with the attempt-bound refusal. Recognized guest reasons are reported by name. Other bounded refusal lines are represented by a digest.

An uncertain or retryable startup outcome stays with the original run. When a Tools transaction of the run is still open, or the refusal is `OUTCOME_UNKNOWN`, busy, carries `retry_after`, or names a command other than the same-run stop, `--open` returns that refusal unchanged and neither reaps the desk nor releases its charge. Its emitted command reconciles the original transaction, and the same run can then open or stop. After a proven startup failure, the driver attempts signed settlement for that run and returns its same-run stop command. If that settlement is refused, the driver refusal keeps its startup code and its same-run stop command and adds `settlement_code`. That stop re-enters the same signed settlement and replays any open Tools transaction of the run. If the driver had saved an inventory while the scope is still live, stop verifies the same signed launch intent and guardian limits, then obtains the original transaction's Tools registration receipt before reaping. The saved inventory must name the intent transaction and intent receipt digest explicitly. For a reaped zero-birth journal, stop verifies the launch intent, the authenticated `populated=0` observation, the closed spawn gate and the attempt's scope, runtime, capsule and shared-memory paths. If an interruption left a signed zero-birth decision on disk, stop verifies and reuses it before advancing the journal phase. The pinned Tools verifier requires registered launch inventory and observed exit status to release a reaped VM. An already reaped birth without that inventory keeps its reservation and returns `DESK_RECOVERY_LAUNCH_UNREGISTERED`.

For the real-QEMU qualification suite, set `VP_B5_QUALIFICATION_SETUP`, `VP_B5_PROFILE`, and `VP_B5_GUARDIAN` to the durable setup, enrolled profile, and guardian records. The tracked qualification gate checks the accepted image and closure, the measured executable digests, the relay delivery fence and both measured profile digests, and accepts the installed seed pin or the pinned memory enrollment, so the re-measured private profile is qualified by the same gate. The suite uses its own test authority for QEMU and owner-restart checks. Live G02 requires its own separate CLI and MCP receipts.

Step 8 is the same control `test_actual_cli_and_mcp_capsule_r34_launch_stop_and_guardian_recovery` runs on fixtures, done here against the installed desk. Restore the owner record between the two refusals and before step 9.

Step 9 command:

```sh
g02_cli "g02-$G02_TAG-stop" "{\"op\":\"stop\",\"capsule_id\":\"$G02_CAPSULE_ID}"; echo "rc=$?"
g02_mcp "g02-$G02_TAG-stop-mcp" "{\"op\":\"stop\",\"capsule_id\":\"$G02_CAPSULE_ID}"; echo "rc=$?"
systemd-run --user --scope --slice=newton-ia.slice -p MemoryHigh=6G -p MemoryMax=8G \
    env -u DISPLAY -u WAYLAND_DISPLAY taskset -c 0-15 \
    python3 -B "$G02_ROOT/daemon-adapter/tools/b5_desk_gate.py" --state "$G02_STATE" --check --live-lines "$G02_LIVE_LINES"
```

### Hosted Notepad computer use

Use the authenticated Muse CLI for Wender's text-only planner. Enroll the verified Muse executable at `$HOME/.local/share/metaviewer/cu-vm/muse` or set `G02_CU_VM_MUSE` to its absolute path. With no enrollment or explicit setting, the runner accepts `$HOME/.local/bin/muse` when it passes the same ownership checks. The executable and its parent directories must be owned by the user or root and protected from group and other writes. The launcher preflight verifies the canonical owner-only `XDG_RUNTIME_DIR` and its executable mount. When `XDG_RUNTIME_DIR` is unset, it checks `/run/user/$(id -u)`. Set `G02_CU_VM_EVIDENCE` to an existing canonical directory owned by the running user with mode `0700` on persistent storage, outside `/tmp`, `/var/tmp`, `/dev/shm` and `/run`.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G \
  env -u DISPLAY -u WAYLAND_DISPLAY \
  G02_CU_VM_GOAL='write the word ALFA in the editor and save' \
  G02_CU_VM_EVIDENCE="$G02_CU_VM_EVIDENCE" \
  bash docs/b5/G02_RUN.sh --private --cu-vm cli mcp
```

Each lane opens a fresh `notepad-vm` desk. Vision reads the verified `vp_capture_call.guest_frame` bytes and identifies the Notepad toolbar, filename and editor line. Wender receives the goal and recognized state categories and selects a keyboard action from the options that state permits. `vp_guest_call` sends the action through Core. The runner corroborates the focus acknowledgement with Core's admitted native receipt. It joins the receiver's authorization and delivery events by proposal ID for keyboard input. Each lane writes `cu-vm.jsonl` beside its `LIVE_LINES.jsonl`. Success requires a fresh capture that shows the requested word and an exact saved `note.txt` export, followed by a public stop, an authenticated empty-scope record, a signed same-run release and a matching `END`. Raw frames stay in shared memory. The checked PNG is named by lane and capsule ID.

The public desk input route is keyboard-only. Click, move, drag and scroll are ABSENT — do not invent. Pointer support needs an advertised guest input variant, a guest receiver, and an authoritative frame and coordinate transform carried into Core admission. The current public keyboard route records the planner's frame hash and Core's delivery separately. Core binds its own observation at dispatch. Exact planner-frame admission is ABSENT — do not invent.

## 4. Pass and fail

G02 / T20 passes when every row of section 3 has its receipt, the refusal of step 6 and the restored input of step 7 are on record, and step 10 joins the chain for the exact `run_id`. It fails closed on any of these: an accepted agent input after the takeover; a restored input that never reaches the guest; a release whose `populated` is not 0; a witness that does not bind the attempt, profile, backend, host, boot and invocation; a charge that survives release.

The installed G02/T20 sequence remains unverified. The UI receipt of step 4 and the installed attachment values in P4 are ABSENT — do not invent.
