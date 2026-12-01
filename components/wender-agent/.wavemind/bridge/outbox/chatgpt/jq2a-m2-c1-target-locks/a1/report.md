# jq2a-m2-c1-target-locks — builder report a1

## Source evidence

- Repository: oguirado/wender-agent. Explicit ref on source reads: **bridge/integration**. GitHub commit resolution observed **21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b**; exclusive writer branch was created from that exact SHA. Task metadata / task.md name the older bf75fbdbbe9763693fea720d8e8e61075b452488; the live ref was newer, so the actual observed commit is reported, not the stale task metadata.
- GitHub fetch_file was used for the task card, task JSON, and all 19 named bound files on the explicit integration ref: actor.py, cdp_executor.py, coordinates.py, api_path.py, the two jq1_a7 specs, and all 13 named existing tests. Source file actor.py was also read as base64 and UTF-8 on that ref. Canonical wender/perceive/session_registry.py was probed and returned GitHub 404 (AUSENTE).
- The original integration actor.py blob SHA-1 was **18162d8073338ed1ecebc84c0baad1b865b29763**. SHA-256 was calculated over its fetched 3,281 ASCII/UTF-8 file bytes with a direct SHA-256 implementation; the implementation independently reproduced the standard abc test vector. This is a SHA-256 of the source bytes, not a Git blob SHA-1.
- After publication, explicit-branch GitHub readback confirmed actor.py SHA-1 **a50f17e4a1876dcd11d0e397eb6b5e0da29a7e0f**, target_lock_registry.py **dade166ba1440d57f99fc0ceaf98fd6cf112eda6**, and test_jq2a_m2_c1_target_locks_implementation.py **15fae893222a49a46e474a5edbc687b2080328fa**. All three are byte-for-byte equal to the local VM-tested copies. Design note readback returned SHA-1 **14f946d73e1a02757a6a7999f1d902e0d7193672**.

## Evidence answers

- **E0 (request_index 0)**, SHA-256 of wender/act/actor.py at the integration ref: **44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e**
- **E1 (request_index 1)**, verbatim source line 1: 
  `# @module {"id":"wa.act.actor","layer":1,"owner":"ACT","deps":[],"book":"HB-WA-s2-act"}`

## Changes

1. **wender/act/actor.py** — bare string/bytes path arguments raise TypeError; pre-acquired ActorLock context remains compatible; bare context is TypeError-compatible ActorBusy. A distinct metadata lock keeps holder consistent around primitive acquire/release and preserves it when a release fails; legacy execute remains a stub.
2. **wender/act/target_lock_registry.py** — new production TargetLockRegistry, nonblocking canonical TARGET acquisition shared by wrappers for one registry, record/generation validation, explicit capsule/screen resource aliases, immutable canonical provider/fallback records, issued-nonce/identity/owner fencing, expiry without auto-reap, sent-claim quarantine until positive quiescence.
3. **tests/test_jq2a_m2_c1_target_locks_implementation.py** — 12 real production API unit tests with fake registry and clock, including mutant per-instance-lock and expiry-auto-reap distinctions, valid independent-target and acknowledged-release controls, forgery, replay, stale generation, bare entry and primitive-release failure.
4. **docs/spec/jq2a_m2_c1_target_locks.md** — APIs, selected canonical resource prerequisites, invariant and ordering reasoning, source coordinates, explicit failure-to-integrate limits and AUSENTE dependencies.
5. **.wavemind/bridge/outbox/chatgpt/jq2a-m2-c1-target-locks/a1/report.md** — this source- and VM-grounded report.
6. **.wavemind/bridge/outbox/chatgpt/jq2a-m2-c1-target-locks/a1/result.json** — machine-readable source binding, evidence answers, paths and collection signal.

## Test output observed

Ran in a local **VM**, Python 3.13.5, against the exact published production and task-test source bytes (verified via Git blob SHA-1); no live system was launched:

    python3 -m unittest tests.test_jq2a_m2_c1_target_locks_implementation tests.test_jq1_a7_bare_lock tests.test_jq1_a7_path_shape
    ----------------------------------------------------------------------
    Ran 21 tests in 0.006s

    OK

The two existing actor-regression files were reproduced locally from their fetched GitHub source and confirmed byte-identical by blob SHA-1: test_jq1_a7_bare_lock.py = ecedcfe884585a2b2f851fb367b66222e458f446 and test_jq1_a7_path_shape.py = b14ab754be2a1dd9c414844d7e06356cddf74577. The new named acceptance submodule alone also ran successfully (12 tests; local VM). No network, X, Godot binary, subprocess or disk frames were used. No host time or performance claim follows.

The broader existing regression modules referenced by the task were read through the connector but **not run in a complete repository checkout**, because the VM did not have all their import dependencies and fixture trees. No claim of complete legacy regression success or independent conductor acceptance is made. Pinned expectedFailure results are never counted as passing evidence.

## Limitations

- The canonical session_registry provider and confirmed stream/epoch/focus/readiness guards are not merged at the observed ref. Production uses the authorized identical-order frozen fallback records, with positive typed fake records for offline tests.
- This implementation only reserves/marks/releases TARGET; it does not wire the existing CDP, API, AX, coordinate or Godot executors. The old execute stub remains a refusal. A future dispatcher must gate all prerequisite checks before transport, treat scroll as potentially sent, prevent coordinate fallback for irreversible operations and quarantine ambiguous outcomes.
- The slot map is process-local; a verified cross-process authority, host focus-domain evidence, total submission ordering and live quiescence evidence are not supplied by this task.

## ABSENT

- wender.perceive.session_registry and independently verified full integration dispatch gates: **AUSENTE**.
- Full offline legacy regression run, live CDP/Godot validation, focus/geometry freshness integration and host/CI acceptance: **AUSENTE**; not replaced with success assertions.
