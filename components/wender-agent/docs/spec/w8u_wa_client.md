# W8U WA finite step client — PREPARED (production dependencies HOLD)

## Source binding

Task: `w8u-wa-client a1`. Repository: `oguirado/wender-agent`.
Original bound ref: `bridge/integration`, observed commit:
`0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`.
The base later advanced to `5a2644e752ebf5551705ab8205bef4f6eecd2a11`
with only another task's inbox files; this worker's source binding remains
the original observed commit.

Citations to that bound source:
- `wender/act/actor.py:13-17` defines path selection. At
  `wender/act/actor.py:101-102` `execute` is a v0 stub; the caller must
  explicitly choose `W8UStepClient`, not silently fall back.
- `wender/perceive/session_registry.py:58-71` defines the typed Handle;
  `:188-204` ActionRequest; `:374` SessionRegistry's injected clock;
  `:450` `resolve(handle)` for active records.
- `wender/act/window_scheduler.py:252-265` defines WriterFence binding;
  `:331-360` authorizes/checks transport writes; `:373-382`
  quarantines a resource; `:400-417` defines DispatchContext and
  `send(callback)`. No `WriterFence.send` exists.

## Interfaces and contract

Production client: `wender/act/w8u_client.py`. Public entry point:
`W8UStepClient(channel_factory=..., seat=SeatEvidence(...),
clock=..., result_schema=..., verify_applied=...).execute(action,
dispatch=host_dispatch_context)`.

The factory opens a **step-only**, bounded synchronous channel:
`send(canonical_bytes)`, repeated `read(max_bytes)` through exact
`b''` EOF, `wait()` returning the transport exit code and `close()`.
Neither action transport nor the frame channel is created by this client.
Caller supplies authenticated seat/frame evidence and an independent
effect verifier; the production result schema must be revision-pinned
externally, never invented here. No shell, configurable argv/env,
application spawn or network fallback.

Action objects have the exact 13 keys of `w8u.action/v1`. Inputs and
responses are finite closed JSON, canonical UTF-8, <= 64 KiB; duplicate/
unknown keys, bool-as-int, floats, malformed UTF-8 and trailing values
are rejected before any new actuator call. Pointer coordinates are
device pixels checked against an exact trusted width/height, and the
allowed move/click/down/up/scroll variants have no optional keys.
Keys have a finite named set, ordered unique modifiers and held-state
release checks. Text requires editable focus, type mode, no NUL and
at most 4096 UTF-8 bytes. Wait duration is integer 0..5000 ms and
fits within the already-authorized action deadline.

A response must match every defined result key, including
`action_id, action_seq, lease_id, epoch`, with exact types. Status
`admitted` is not `applied`. An `applied` outcome requires a trusted
independent verifier for effect tick and outcome digest. Host dispatch
must additionally match the ticket, actor handle/generation/lifetime,
focus lease/epoch and absolute deadline; actual sending crosses
`DispatchContext.send` and its WriterFence linearization point.
Identical replay of a known result sends nothing; changed replay is
refused. Possible emission followed by lost or inconsistent ACK causes
persistent local quarantine, propagation to the host writer resource,
and refusal to retry under another action ID.

## Test gate and evidence

Owned production test module is now published in
`tests/test_w8u_wa_client_unit.py`. Its exact gate is:

```sh
python3 -m unittest tests.test_w8u_wa_client_unit
```

Observed on the local VM copy whose two owned Python files have the
**same Git blob SHA** as the files read back from this branch:
`w8u_client.py = c886938600c61527b12dab93df85fbbf43c71576`,
`test_w8u_wa_client_unit.py = 1814770fd0984c573084bf3a0f82cd120e372806`.

```text
...................
----------------------------------------------------------------------
Ran 19 tests in 0.007s

OK
```

This local VM suite uses structural compatibility copies of
`SessionRegistry` and `WriterFence/DispatchContext`, based on their
bound source interfaces. The 19 tests have no skip, expected-failure
or unexpected-success result. Positive/must-refuse vectors share the
invocation, exercise UTF-8 byte fragmentation and true EOF, count
step-channel openings, closes and fake effects, use deterministic
clocks and an in-scope disk-sink spy. No physical host interaction,
pixels written to disk, installed X server or external processes.

**Important limitation:** the full real repository checkout was not
available inside this VM; running the gate against merged production
owners and obtaining a remote CI status remains unverified. The
earlier platform write rejection was resolved by a new publication
attempt with reviewed test content. The published file was read
back and matched the VM test blob SHA. The PR remains a collection
artifact, **not ACCEPT**.

## Dependencies on other owners / AUSENTE

Production `w8u-lane-ui-step`, `w8u-lane-ui-seat` and
`w8u-os-contract` revisions are not demonstrated merged and pinned
at the observed ref. The wire binding/result magic, full END numeric
errors/digest domains, exact XWD common subset and same-grab canonical
pair, initial ACK seq-zero reserved capacity, capacity-one exhaustion,
duplicate ACK, credit inflation (`E_CREDIT`), frame/receipt bindings,
STOP/END/EOF joined reader exit and independent host-target
acceptance are **AUSENTE** for this worker. They are not simulated
as production values and must be validated by their actual owners
before promotion beyond PREPARED/HOLD.
