# JQ2A M3 C2 — target-bound parallel PERCEIVE

## Source and scope

GitHub connector reads at the explicit ref `bridge/integration` on
2026-10-20 resolved to `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`.
The inbox task card/metadata separately name the earlier
`c1a7739cf837fe625b91ae5ee7ff4f418e695a15`; evidence in this
attempt applies to the **live ref actually read**, not that older SHA.

Bound source coordinates: `wender/perceive/vision_bridge.py` (the
`screen_identity`, `changed_regions` anchors); `wender/perceive/vision_adapter.py`
(`Frame`, `FakeVisionEngine`, `fuse_regions` anchors);
`wender/perceive/vision_engine_real.py` (`RealVisionEngine`, `_WORKER`);
`wender/perceive/affordance.py` (`reference_detect`, `to_state`);
`docs/spec/fx2_f10_perceive_v_note.md` §§3–5; and the seven named
bound regression test modules. All were accessed through the connector
with `ref=bridge/integration`. No cross-repository imports.

## Public API and representation

- `parallel_perceive.perceive_many(observations, *, adapter, runner=None)`
  returns one `PerceptionResult(handle, observation | None, error | None)`
  at **each original input index**, never at completion index.
- `vision_bridge.screen_identities(observations, *, adapter=None, runner=None)`
  delegates to it. Existing `screen_identity(Frame, *, adapter=None)` and
  `changed_regions(Frame, Frame, *, adapter=None)` are unchanged.
- When `wender.perceive.session_registry` exists, import its canonical
  `Handle`, `FrameRef`, `Observation`, `PerceptionResult`. Because
  that module was **absent at the observed ref**, the owned production
  module provides exactly ordered frozen fallback fields. Only
  `ModuleNotFoundError` naming that provider is caught. Duck-typed
  external handle fields are compared structurally.
- A successful result contains a new `Observation`. Its copied
  `state["_perception"]` has `handle` (kind/canonical_id/generation),
  `epoch`, `frame_seq`, `dpr_ppm`, `screen_identity`,
  `descriptor_hex` (optional adapter fingerprint), device-pixel
  `regions`, and per-target CSS `fusion`. This is **an observation
  envelope**, not a validated replacement for a strict canonical STATE;
  consumers must project the original AX state separately.
- `vision_adapter.fuse_regions` retains its prior arguments and adds
  `handle=None, epoch=None` after the existing keyword-only IoU
  arguments. Target-bound calls require an explicit binding such as
  `{"state": original_state, "handle": handle, "epoch": epoch,
  "dpr_ppm": dpr}`. Handle, epoch and DPR mismatches fail closed before
  any hits; node-specific target/epoch tags and AX viewport DPR are
  checked when present. Legacy unbound calls preserve old output shapes
  and exact integer endpoint flooring.

## Invariant reasoning

**INV-M3-1 (admission and index).** Each item checks a supported handle
kind, nonnegative integer generation/epoch/local sequence, matching
FrameRef handle/epoch/sequence, positive integer DPR, consistent AX
viewport DPR when supplied, positive dimensions, contiguous
`uint8[H,W,3]` or exact-length raw RGB24 bytes, and SHA-256 of the
copied pixel bytes. The copy is owned, contiguous and read-only before
submitting *any* worker. A rejected item returns
`VALIDATION_ERROR:<class>:<reason>`, never a fabricated success.
Every mapped result carries its original integer index, protecting
against reverse completion order.

**INV-M3-2 (temporal isolation).** Work is partitioned by
`(kind, canonical_id, generation, epoch)`, not by frame dimensions.
Sequences require strictly increasing local `frame_seq` and
unchanged width/height within an epoch. Each group's worker begins with
`previous=None`; on failure it resets the predecessor rather than
skipping an unaccounted frame. A sibling window, reused canonical ID
with a newer generation, or geometry/navigation epoch can never
supply the predecessor. A first frame has no changed regions.

**INV-M3-3 (deterministic offline work).** A lazily created process-wide
`ThreadPoolExecutor(max_workers=4)` persists across batches; no more
than four groups are admitted to `map` at a time. An injected
`runner.map(callable, jobs)` may return groups in any order; each
returned index is checked and deduplicated. A runner exception leaves
completed items intact and turns *undelivered* items into
`RUNNER_ERROR` results, without repeating dispatch. Engine and fusion
exceptions produce `PERCEPTION_ERROR` on that item only. Engine
determinism/reentrancy is an adapter precondition for concurrency
equivalence; tests compare injected stateless adapters at 1 and 4
workers, including fingerprint bytes. No action, transport, focus
mutex, session navigation or disk/frame artifact IO is performed
inside PERCEIVE; the existing real engine adapter remains host-injected.

**G M3 2/4 (AX, DPR).** The batch creates a fresh target/epoch/DPR
envelope for each call to `fuse_regions`. Nodes from a sibling STATE
cannot be substituted via an unbound caller state. The legacy
device-to-CSS floor-on-both-endpoints rule applies per observation's
DPR, not a process-wide global. Positive overlapping same-target
regions still fuse.

## Offline test plan and integration boundary

`tests/test_jq2a_m3_c2_parallel_perceive_implementation.py` exercises
both bridge and production worker paths: reversed group completion vs
serial/4-worker descriptors; sibling predecessor poisoning;
epoch/generation separation; SHA, noncontiguous RGB and sequence
rejections; mutation of the stream's source pixels after admission;
sibling AX namespace vs same-target positive overlap; DPR 1x/2x;
runner death preserving completed results; isolated adapter exceptions;
and forbidden disk-open fixture.

**AUSENTE / blocked integration prerequisites:** canonical
`wender.perceive.session_registry.py` is missing from the observed
integration ref. No verified, merged integration gates for the upstream
identity/stream ownership, readiness, scheduler/focus/actuation routing,
Godot, capsule-child canonical actuation resource, or a sealed
cross-repository vision-engine M4 pipeline were established by this
worker. Accordingly this change implements **offline batch APIs**
against the specified structural values, but does **not** dispatch
actions or claim integration/deployment readiness. Do not bypass
prerequisite gates with a no-op success. The required ordering remains
identity/streams → ownership/perception → readiness → scheduling/Godot
→ scorecard. Host collection must run the full repository gate and
offline regressions; a VM harness built without a full checkout
cannot establish acceptance, live performance or real-system safety.
