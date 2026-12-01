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
The operator attachment needed for `role_switch` is ABSENT — do not invent.
The agent CLI and MCP return `policy_denied` for takeover and release requests,
including requests that declare an operator caller. A separate copy of the agent
MCP attachment still authenticates as an agent. The desk Core verifies the host
UID and registration, and the daemon currently refuses native VM role changes.
`G02_RUN.sh` stops at the registry check before opening a desk while this
operation is unavailable.

## 2. Preconditions

| # | Must hold | How to read it |
|---|---|---|
| P1 | `b5_r3_install_preflight.py` printed `ready` and exited 0 | `R3_INSTALL_PLAN.md` step 8 |
| P2 | Tools published `desk:true` READY for the new profile on `/run/user/1000/viewpoint-tools/fcbootl-next.sock` | `b5_desk_preflight.py --check` exits 0 |
| P3 | The owning front's `LIVE_LINES.jsonl` has no open `START` for `vm-desk:notepad-vm` | `b5_desk_gate.py --check` |
| P4 | The Core config, Core socket, session id, agent instance and Core instance of the running Atalaya desk, and the owning front's `LIVE_LINES.jsonl` | ABSENT — do not invent. Take them from the attach environment the operator launched the desk with. No `current.env` exists on the host today. |
| P5 | `DISPLAY` and `WAYLAND_DISPLAY` unset in the agent shell; the operator has the graphical desk in front of them | `env | grep -c '^WAYLAND_DISPLAY=\|^DISPLAY='` prints 0 |
| P6 | Host memory above the floor and `/dev/shm` under 60 percent | `df --output=pcent /dev/shm` |

```sh
export G02_ROOT=<installed controller source root>        # R3_ROOT in the install plan
export G02_STATE=/home/OPERATOR/.local/state/viewpoint-main/livedrv-B5
export G02_PYDEPS="$R3_PYDEPS"
export G02_TAG="g02-$(date -u +%Y%m%dT%H%M%SZ)-$(head -c 4 /dev/urandom | od -An -tx1 | tr -d ' \n')"
export G02_STRING="ATALAYA-$G02_TAG"
export XDG_RUNTIME_DIR=/run/user/1000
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

`mcp-session.json` names the installed tree as `repo` and the attach environment file as `attach_env`. Before the first call, `tools/list` through the same server must list `vp_capsule_call`. An empty list means the MCP manifest or registry pin does not match the installed tree: stop and re-run the install preflight.

## 3. The sequence

| Step | Actor | Public operation | Expected receipt | Refusal that proves the fence |
|---|---|---|---|---|
| 1 Open | AI, CLI; then AI, MCP with a new request id | `add`, args `{"op":"add","kind":"vm","mode":"agent","profile_id":"notepad-vm"}` | `ok: true`; journal `desk-<run_id>/grant.json`, signed `vp.desk_launch_intent_receipt/v1`, `launch.json` inventory, `terminal-open.json` with `launch.id`; Tools-signed `vp.desk_launch_receipt/v1`; evidence `<launch id>.json` under `evidence_root`; `LIVE_LINES` `START` for `vm-desk:notepad-vm` with the `run_id` | a replay with the same request id and changed args gives `REQUEST_ID_CONFLICT` |
| 2 Focus the guest editor | AI | `vp_guest_call.focus` with the open capsule and incarnation | once bound: a guest focus acknowledgement bound to the active `slot_id` and incarnation | input addressed to another slot is refused before the guest sees it |
| 3 Type the run-specific string | AI | `vp_guest_call.input` with text, then the save chord in a fresh request | once bound: the fence record shows `authorized` then `delivered` for exactly one input unit | the same text sent without a lease is refused, and no prefix reaches the guest |
| 4 Capture document and framebuffer | AI | `vp_capture_call.guest_frame` with the open capsule and incarnation | once bound: document export and framebuffer capture, each with a digest and the `vp.active_desk_incarnation/v1` it belongs to; `G02_STRING` appears once in both | a capture addressed to a stale incarnation is refused |
| 5 Operator takeover | operator | ABSENT — do not invent (`vp_capsule_call.role_switch` is unbound) | once bound: Core commits the role switch; the lease names the operator; `vp.active_desk_incarnation/v1` moves to the new incarnation | a switch that loses the race leaves the old authority closed and the durable no-input fence shut |
| 6 Refuse further agent input | AI, then operator checks | another input attempt with a distinct marker | an r34 refusal with `reason`, `retry_after`, `retry_on`, and `next_command` on CLI and on MCP, with the same `run_id`; neither the new marker nor a prefix of it in the guest document or framebuffer | this step is itself the refusal proof; an accepted input fails G02 |
| 7 Guardian recovery | AI, CLI and MCP | `add` against an owner record whose `guardian.path` is a broken JCS document; then the emitted `next_command` | `DESK_GUARDIAN_POLICY_MISMATCH` r34 refusal on both entries; each `next_command.argv` run inside its scope returns `opened` for the original `run_id`; the same argv with `--open` replaced by `--stop` returns `stopped`; no Tools reservation remains for the run | a refusal without `next_command`, or one that does not settle the original `run_id`, fails |
| 8 Release with reap witness | AI, CLI and MCP | `stop`, args from the `capsule_id` the step 1 reply returned | `stop-request.json`, `terminal-stop.json`, `closure.json`, `witness.json` (`vp.reap_witness/v1`), `release.json` (Tools-signed `vp.slot_release_receipt/v1`, `disposition: released`, `release_basis`); debit equal to the grant's `ram_reservation_bytes`; `LIVE_LINES` `END` with rc 0 | `--stop` with `--desk-transaction`, or `--stop` with `--replaces-run`, is refused on the grammar before any signal |
| 9 Join the chain | AI | `b5_desk_gate.py --check`, then the driver with `--replay --desk-transaction <id>` | one `START` and one `END` for the run; `release.json` verifies under `fcbootl-next/signer.pub.pem`; `proof_ref` equals the witness id and digest; the replay settles the transaction without a second birth | an unsettled transaction keeps its `START` without `END` and keeps the charge |

Step 7 is the same control `test_actual_cli_and_mcp_capsule_r34_launch_stop_and_guardian_recovery` runs on fixtures, done here against the installed desk. Restore the owner record between the two refusals and before step 8.

Step 8 command:

```sh
g02_cli "g02-$G02_TAG-stop" "{\"op\":\"stop\",\"capsule_id\":\"$G02_CAPSULE_ID}"; echo "rc=$?"
g02_mcp "g02-$G02_TAG-stop-mcp" "{\"op\":\"stop\",\"capsule_id\":\"$G02_CAPSULE_ID}"; echo "rc=$?"
systemd-run --user --scope --slice=newton-ia.slice -p MemoryHigh=6G -p MemoryMax=8G \
    env -u DISPLAY -u WAYLAND_DISPLAY taskset -c 0-15 \
    python3 -B "$G02_ROOT/daemon-adapter/tools/b5_desk_gate.py" --state "$G02_STATE" --check --live-lines "$G02_LIVE_LINES"
```

## 4. Pass and fail

G02 / T20 passes when every row of section 3 has its receipt, the two refusals of step 6 are on record, and step 9 joins the chain for the exact `run_id`. It fails closed on any of these: an accepted agent input after the takeover; a release whose `populated` is not 0; a witness that does not bind the attempt, profile, backend, host, boot and invocation; a charge that survives release.

The installed G02/T20 sequence remains unverified. A public operator attachment for step 5 and the installed attachment values in P4 are ABSENT — do not invent.
