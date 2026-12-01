# JQ2A M3 C2 — parallel PERCEIVE worker report (a1)

## Source evidence

Read over the installed GitHub MCP connector with an **explicit**
`ref=bridge/integration` for every bound file. At the beginning of this
session the ref resolved through the GitHub branch API to commit
`21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`. This is newer than
the task metadata's recorded `c1a7739cf837fe625b91ae5ee7ff4f418e695a15`;
the actual live ref, not the old metadata commit, was read. The task card
and task.json were read at the same explicit ref.

Bound paths read: `wender/perceive/vision_bridge.py`,
`wender/perceive/vision_adapter.py`,
`wender/perceive/vision_engine_real.py`,
`wender/perceive/affordance.py`,
`docs/spec/fx2_f10_perceive_v_note.md`,
`tests/test_vision_adapter.py`,
`tests/test_fx2_f10_j1_affordance_constellation_and_safety.py`,
`tests/test_fx2_f10_j2_vision_adapter_dpi_and_iou_fusion.py`,
`tests/test_jq1_a5_adapter_validation_and_boundary_fusion.py`,
`tests/test_jq1_a5_cross_dpi_rerasterization_c.py`,
`tests/test_jq1_a5_real_bridge_audit_and_guards.py`, and
`tests/test_jq1_a5_vision_bridge_ram_contract.py`.

Evidence was computed from fetched UTF-8 file content with a
SHA-256 implementation sanity-checked against the `abc` test vector.
Both first-line answers are literal lines, without their terminators.

## Evidence answers

- **E0 / request_index 0**: `5dbf6ca65613ff42fe1096101603f217d0688c2636fdcc5330ff3764fb143869`
- **E1 / request_index 1**: `# @module {"id":"wa.perceive.vision_bridge","layer":2,"owner":"PERCEIVE","deps":["wa.perceive.vision_adapter"],"book":"HB-WA-s1-perceive"}`
- **E2 / request_index 2**: `534ad548e1ceee8f062117f0b7386a5ed6066af907dd7e13e784487fa598118a`
- **E3 / request_index 3**: `# @module {"id":"wa.perceive.vision_adapter","layer":2,"owner":"PERCEIVE","deps":["wa.state.schema"],"book":"HB-WA-s1-perceive"}`

The source blob SHAs returned by the connector were
`05cefc2e7d764332b511c1246765eee13e7f9501` (vision_bridge.py)
and `255e285a014f405e6fb3ded9b42a6e8572e1eff9` (vision_adapter.py).
These Git blob hashes are **not** the SHA-256 evidence answers.

## Changes

One explicit-branch commit per owned path on
`bridge/jq2a-m3-c2-parallel-perceive/a1`, based on the observed
integration commit. All five implementation paths were read back from
the task branch and verified to contain their expected entry points.

1. `wender/perceive/parallel_perceive.py` — new
   `perceive_many`; canonical-provider-only import with narrowly
   gated frozen fallback; validation of handle/epoch/local sequence/
   geometry/DPR and SHA-256; contiguous read-only owned RAM frame
   snapshots prior to runner admission; independent target-incarnation
   temporal groups; at most four concurrent group admissions to one
   persistent bounded pool; per-index `PerceptionResult` receipts,
   optional exact descriptor, per-target fusion, and runner-death
   isolation. Commit `455131118379d65a9c9c0fead2ffdab400d2253a`.
2. `wender/perceive/vision_bridge.py` — adds
   `screen_identities` delegation, preserving both old
   explicit-Frame APIs. Commit `3720fa4daf34a2572bf207c16956fa353e234c14`.
3. `wender/perceive/vision_adapter.py` — adds keyword-only
   target handle/epoch and checks AX namespace, viewport/DPR and
   node-level metadata when present; the legacy unbound fusion path
   remains intact. Commit `1681058067973ec8f171df7156c63d673e36a16c`.
4. `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py` —
   nine ordinary production-path adversarial tests for completion
   reversal, serial equivalence, isolated temporal groups, partial
   failure, owned RAM, AX namespaces, and target-specific DPR.
   Commit `01f742497870aa360c0098311e2bd9b1aa6c8ab2`.
5. `docs/spec/jq2a_m3_c2_parallel_perceive.md` —
   records API, source coordinates, invariants, verification scope,
   and blocked integration prerequisites.
   Commit `1ec668c610c34188484712512ea16f1dfc6225c7`.
6. This report and `result.json` are the two remaining outbox
   deliverables in the same branch/PR.

## Test output observed

The specified new test module was run in the **VM**, with:
`PYTHONPATH=/mnt/data/jq2a_m3_c2_vm python3 -m unittest -q tests.test_jq2a_m3_c2_parallel_perceive_implementation`.

Observed: `Ran 9 tests in 0.014s`, `OK`. An earlier verbose
VM run of the same nine tests also passed. The VM contained the new
production worker source plus **reconstructed minimal stand-ins** for
legacy adapter, bridge and state dependencies, because a complete
repository checkout was not available in the execution environment.
This is valid **preliminary VM harness** evidence only, **not** a
claim that the exact submitted GitHub tree passed the full gate.
A later GitHub connector readback confirmed the five published path
blobs, not their runtime integration behavior.

The required full-tree gate
`python3 -m unittest tests.test_jq2a_m3_c2_parallel_perceive_implementation`
and the bound offline regression modules were **not run against a
complete checkout**. The orchestrator must execute these gates;
`expectedFailure` and unspecified host timings are not treated
as passing evidence.

## Limitations

- This is an offline pure-RAM batch boundary, not an end-to-end action
  dispatcher. It does not claim locks, focus ownership, scheduler,
  capsule actuation, Godot transport, or stream lifecycle gating.
- The canonical provider `wender.perceive.session_registry` was
  missing at the read ref; fallback record definitions are exactly
  field ordered but cannot certify a provider that has not landed.
- The `Observation.state["_perception"]` augmentation is an
  auxiliary observation result, not a strict canonical STATE schema.
- Determinism across workers assumes the injected adapter has
  deterministic, reentrant pure-RAM operations. No unverified
  cross-repository sealed M4 pipeline or subprocess-backed real
  engine was executed.
- The task's original earlier commit differs from the observed live
  ref; future rebases or integration movement require independent
  verification. A PR is a collection artifact, not acceptance.

## ABSENT / AUSENTE

**AUSENTE:** canonical `wender/perceive/session_registry.py` at
`bridge/integration`, confirmed by an explicit-ref GitHub file
read returning HTTP 404.

**AUSENTE (verification):** upstream identity-and-streams gate,
ownership-and-perception integration gate, readiness gate,
scheduling/focus/Godot and capsule-child actuation-resource gates,
and host scorecard are not established by these bound files or
available VM execution. No integration dispatch has been allowed
or represented as a no-op success.

**AUSENTE (runtime evidence):** full-repository new-module gate and
existing offline regression outputs; real CDP/T2/X11/Xvfb/Godot
or external vision-engine execution; host performance claims. No
frames were saved, and no live system was launched during VM tests.
