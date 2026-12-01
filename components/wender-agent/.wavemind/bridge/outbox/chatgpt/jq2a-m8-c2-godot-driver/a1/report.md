# jq2a-m8-c2-godot-driver a1 — implementation report

## Source evidence
- Read task.md and task.json at GitHub ref `bridge/integration`; observed head commit `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b` (newer than task card's `fe497bb6c2d2c4a1d6e8b4ce4a5ac3117b171d0b`). Created `bridge/jq2a-m8-c2-godot-driver/a1` from the observed head.
- Explicit-ref GitHub reads covered `wender/perceive/godot.py`, `wender/act/godot_executor.py`, `wender/state/schema.py`, `wender/state/wender.state.v1.schema.json`, `wender/act/actor.py`, `wender/perceive/browser.py`, `wender/perceive/ax.py`, `wender/perceive/cdp_pipe.py`, `wender/perceive/cdp_port.py`, and all task-bound Godot, browser/AX, schema and multi-window test modules. No default-branch source was used.
- Base state and UITree are separate closed records. Real public `GodotExecutor.dispatch` owns sequence admission, trusted authority, irreversible proposals, confirm replay and automated-main-save restrictions. Outbox outcomes are validated by real `read_outbox_batches`.

## Evidence answers
- E0 request_index=0 SHA-256 of `wender/perceive/godot.py`: `c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858`.
- E1 request_index=1 exact first line: `# @module {"id":"wa.perceive.godot","layer":1,"owner":"PERCEIVE","deps":["wa.state.schema"],"book":"HB-WA-s1-perceive"}`
- E2 request_index=2 SHA-256 of `wender/act/godot_executor.py`: `2dc917d17c36cce1f339031045ef460861e34835edfe541834f2f05b4740d127`.
- E3 request_index=3 exact line 572: `    def dispatch_batch(`

## Changes
- `wender/act/godot_window_driver.py`: structural-injection GodotWindowDriver, per-instance pending T2 bytes/command sequence/tick/basis, closed-state and UITree validation, actor+focus+writer fence nonblocking claims, real executor dispatch and confirmation guards, retained tick stamps and 24-record oversize/backpressure handling. Local admission returns pending; only matching validated T2 can return applied.
- `tests/test_jq2a_m8_c2_godot_driver_implementation.py`: ordinary RAM-only public-path tests with real GodotExecutor; independent Godot/CDP claims, rejected shared-cursor/forged-sequence mutants, proposal replay and automated main-save refusal, allowed test-slot confirmation, strict T2 frame/basis/epoch/tick evidence, oversized flush, retained tick trail, injected structural adapters and forbidden-I/O fixture.
- `docs/spec/jq2a_m8_c2_godot_driver.md`: API design, source coordinates, invariants and integration limits.
- `.wavemind/bridge/outbox/chatgpt/jq2a-m8-c2-godot-driver/a1/report.md`: this observed-evidence report.
- `.wavemind/bridge/outbox/chatgpt/jq2a-m8-c2-godot-driver/a1/result.json`: exact one-line bridge result, written last.

## AUSENTE production modules and structural contracts
| Missing module at checked ref | Structural contract used now, subject to conductor re-verification |
| --- | --- |
| `wender.perceive.session_registry` | Local *frozen* field-order-compatible `Handle, FrameRef, Observation, Receipt, ActionRequest, ActorLease, FocusLease`, imported from canonical provider when it lands; comparison by fields |
| `wender.perceive.godot_window_target` | Fully injected `target.snapshot()` with handle/incarnation, epoch, frame_seq, committed_tick, validated base+sidecar, basis_sha256 and canonical actuation_resource |
| `wender.act.target_lock_registry` | Required injected `locks.try_acquire(resource, lease)` / `locks.release(resource, claim)`, nonblocking and per canonical destination, including capsule/screen aliases |
| `wender.act.window_scheduler` | Required injected `writer_fence.try_reserve(handle, lease, request, now_ns)` / `writer_fence.release(claim)` plus explicit `focus_policy.authorize(handle, lease, focus)` |
These missing providers DO NOT block a fully injected structural-contract path and are NOT replaced with no-op success; incomplete injected methods raise `PrerequisiteUnavailable`. Reverify with the real modules when merged.

## Test output observed (VM, not host timing)
- `python3 -m py_compile .../wender/act/godot_window_driver.py .../tests/test_jq2a_m8_c2_godot_driver_implementation.py` exited 0; syntax compilation passed.
- `cd /mnt/data/jq2a_m8_c2_work && python3 -m unittest tests.test_jq2a_m8_c2_godot_driver_implementation`: `FAILED (errors=1)`, import error `ModuleNotFoundError: No module named 'wender.act.godot_executor'`. The tool VM contains only the prepared task files, not a complete local checkout. This is NOT a passing gate and is NOT counted as a failed assertion inside the tests.
- Existing Godot, state/AX and multiwindow regression modules could not be executed in this VM for the same missing-checkout reason; they remain unverified. No expectedFailure is counted as success.

## Limitations
- Connector exposes per-file branch-scoped `create_file` calls but no atomic `push_files`. Files are committed separately on the same permitted branch, with result.json last, rather than falsely claiming one atomic push.
- GitHub pull request is collection, not acceptance. The conductor must run the gate and all relevant existing offline regressions in a complete checkout.
- Missing native Godot viewport grab and producer-side 24-record T2 flush enforcement remain **AUSENTE**. No real G-T4/G-T5 frame corroboration; typed fake frames are not proof of a native hook.
- No native Godot, network, X server or browser launched. No frames written to disk. Production shared scheduling and other prerequisite gates remain for re-verification.
